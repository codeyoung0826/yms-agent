"""IN-02 单元测试：资产加载、Prompt、Redis 存储、工具注册表、编排辅助函数。"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.chat.memory import ChatMemory
from app.chat.orchestration import ConversationResult, build_done_payload
from app.core.config import Settings
from app.llm.prompts import PromptAssetError, load_prompts
from app.llm.tool_loop import LoopResult
from app.routing.api_catalog import ApiCatalogError, load_api_catalog
from app.storage.redis import RedisStore, chat_memory_key, create_redis_client
from app.tools.registry import ToolResult, build_default_registry, truncate_preview

REPO_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- Prompt ----


def test_load_prompts_returns_all_nine():
    prompts = load_prompts(REPO_ROOT / "assets" / "prompts")

    assert len(prompts.names()) == 9
    assert "agent-system" in prompts.names()
    assert "你是面向半导体芯片测试" in prompts.agent_system


def test_load_prompts_fails_when_asset_missing(tmp_path):
    (tmp_path / "agent-system.txt").write_text("x", encoding="utf-8")

    with pytest.raises(PromptAssetError, match="agent-system|缺失"):
        load_prompts(tmp_path)


def test_load_prompts_rejects_blank_file(tmp_path):
    for name in (
        "agent-system.txt",
        "api-routing-rerank-system.txt",
        "chat-route-inference-system.txt",
        "dashboard-dataset-reference-inference-system.txt",
        "dashboard-intent-inference-system.txt",
        "follow-up-intent-inference-system.txt",
        "parameter-extraction-system.txt",
        "rag-rerank-system.txt",
        "time-range-inference-system.txt",
    ):
        (tmp_path / name).write_text("   \n" if name == "agent-system.txt" else "ok", encoding="utf-8")

    with pytest.raises(PromptAssetError, match="内容为空"):
        load_prompts(tmp_path)


def test_prompt_library_rejects_unknown_name():
    prompts = load_prompts(REPO_ROOT / "assets" / "prompts")

    with pytest.raises(PromptAssetError, match="未定义"):
        prompts.get("unknown")


# ------------------------------------------------------------ API catalog ----


def test_load_api_catalog_reads_twelve_apis():
    catalog = load_api_catalog(REPO_ROOT / "apis")

    assert len(catalog) == 12
    assert len(catalog.list_visible()) == 12
    names = {api.name for api in catalog.list_visible()}
    assert {"yieldExport", "stdfLotInforList"} <= names
    assert "listAvailableApis" not in names  # 工具名不是 API 名


def test_api_catalog_workflow_only_flags_follow_srs():
    catalog = load_api_catalog(REPO_ROOT / "apis")

    save = catalog.find("sysDashboardSave")
    update = catalog.find("sysDashboardUpdate")
    dataset = catalog.find("stdfFileSearchSave")
    assert save is not None and save.workflow_only and save.workflow_name == "generateDashboardJsonFile"
    assert update is not None and update.workflow_only and update.workflow_name == "generateDashboardJsonFile"
    assert dataset is not None and dataset.workflow_only and dataset.workflow_name == "saveStdfDatasetByQuery"
    assert catalog.find("stdfLotInforList").workflow_only is False


def test_api_catalog_lookup_is_case_insensitive():
    catalog = load_api_catalog(REPO_ROOT / "apis")

    assert catalog.find("STDFLOTINFORLIST") is not None
    assert catalog.find("") is None
    assert catalog.find("notExists") is None


def test_catalog_as_text_lists_every_api():
    catalog = load_api_catalog(REPO_ROOT / "apis")
    text = catalog.catalog_as_text()

    for api in catalog.list_visible():
        assert f"- name: {api.name}" in text
    assert "stdfLotInforList" in text
    assert "required=true" in text


def test_load_api_catalog_fails_on_missing_or_invalid_dir(tmp_path):
    with pytest.raises(ApiCatalogError, match="不存在"):
        load_api_catalog(tmp_path / "missing")

    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ApiCatalogError, match="为空"):
        load_api_catalog(empty)

    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "broken.json").write_text("{not-json", encoding="utf-8")
    with pytest.raises(ApiCatalogError, match="JSON"):
        load_api_catalog(bad)

    invalid = tmp_path / "invalid"
    invalid.mkdir()
    (invalid / "invalid.json").write_text('{"apis": [{"name": "x"}]}', encoding="utf-8")
    with pytest.raises(ApiCatalogError, match="定义非法"):
        load_api_catalog(invalid)


def test_duplicate_api_name_keeps_first_and_warns(tmp_path, caplog):
    payload = (
        '{"apis": ['
        '{"name": "dup", "method": "GET", "path": "/a"},'
        '{"name": "DUP", "method": "GET", "path": "/b"}'
        "]}"
    )
    (tmp_path / "dup.json").write_text(payload, encoding="utf-8")

    with caplog.at_level("WARNING", logger="yms_agent.api_catalog"):
        catalog = load_api_catalog(tmp_path)

    assert len(catalog) == 1
    assert catalog.find("dup").path == "/a"
    assert any("重复" in record.message for record in caplog.records)


def test_api_catalog_filters_disabled_entries():
    from app.routing.api_catalog import ApiCatalog
    from app.schemas.api import ApiDefinition

    catalog = ApiCatalog(
        [
            ApiDefinition(name="visible", method="GET", path="/a"),
            ApiDefinition(name="hidden", method="GET", path="/b", enabled=False),
        ]
    )

    assert [api.name for api in catalog.list_visible()] == ["visible"]
    assert "hidden" not in catalog.catalog_as_text()


# ------------------------------------------------------------- Redis store ----


class _FakeRedisClient:
    def __init__(self) -> None:
        self.data: dict[str, bytes] = {}
        self.expires: dict[str, int | None] = {}
        self.ping_ok = True

    async def ping(self) -> bool:
        if not self.ping_ok:
            raise ConnectionError("down")
        return True

    async def get(self, key: str):
        return self.data.get(key)

    async def set(self, key: str, value: bytes, ex: int | None = None) -> None:
        self.data[key] = value
        self.expires[key] = ex

    async def delete(self, key: str) -> None:
        self.data.pop(key, None)

    async def aclose(self) -> None:
        return None


@pytest.mark.asyncio
async def test_redis_store_chat_memory_roundtrip_with_ttl():
    client = _FakeRedisClient()
    store = RedisStore(client, memory_ttl_seconds=604_800)  # type: ignore[arg-type]

    await store.save_chat_memory("s-1", [{"role": "user", "content": "hi"}])

    assert client.expires[chat_memory_key("s-1")] == 604_800
    assert chat_memory_key("s-1") == "agent:chat:memory:s-1"
    assert await store.get_chat_memory("s-1") == [{"role": "user", "content": "hi"}]

    await store.clear_chat_memory("s-1")
    assert await store.get_chat_memory("s-1") == []


@pytest.mark.asyncio
async def test_redis_store_degrades_on_errors():
    class Broken(_FakeRedisClient):
        async def get(self, key):
            raise ConnectionError("down")

        async def set(self, key, value, ex=None):
            raise ConnectionError("down")

        async def delete(self, key):
            raise ConnectionError("down")

        async def ping(self) -> bool:
            return False

    store = RedisStore(Broken(), memory_ttl_seconds=60)  # type: ignore[arg-type]

    assert await store.get_chat_memory("s") == []
    await store.save_chat_memory("s", [{"role": "user"}])  # 不抛
    await store.clear_chat_memory("s")  # 不抛
    assert await store.ping() is False


def test_create_redis_client_requires_url():
    settings = Settings(_env_file=None)

    with pytest.raises(RuntimeError, match="REDIS_URL"):
        create_redis_client(settings)


# ---------------------------------------------------------------- ChatMemory ----


class _MemoryStore:
    def __init__(self) -> None:
        self.data: dict[str, list[dict]] = {}
        self.clears: list[str] = []

    async def get_chat_memory(self, session_id):
        return list(self.data.get(session_id, []))

    async def save_chat_memory(self, session_id, messages):
        self.data[session_id] = list(messages)

    async def clear_chat_memory(self, session_id):
        self.clears.append(session_id)
        self.data.pop(session_id, None)


@pytest.mark.asyncio
async def test_chat_memory_trims_to_window_and_clears():
    store = _MemoryStore()
    memory = ChatMemory(store, max_messages=3)

    await memory.save_messages("s", [{"i": 1}, {"i": 2}, {"i": 3}, {"i": 4}])
    assert store.data["s"] == [{"i": 2}, {"i": 3}, {"i": 4}]

    await memory.begin("s")
    await memory.end("s")
    assert store.clears == ["s", "s"]
    assert store.data == {}


# --------------------------------------------------------------- Tool registry ----


def test_default_registry_exposes_only_list_available_apis():
    catalog = load_api_catalog(REPO_ROOT / "apis")
    registry = build_default_registry(catalog)

    specs = registry.specs()
    file_paths = [spec.name for spec in specs]
    assert file_paths == ["listAvailableApis"]
    tools = registry.openai_tools()
    assert tools[0]["type"] == "function"
    assert tools[0]["function"]["name"] == "listAvailableApis"


@pytest.mark.asyncio
async def test_registry_execute_returns_catalog_text():
    catalog = load_api_catalog(REPO_ROOT / "apis")
    registry = build_default_registry(catalog)

    result = await registry.execute("listAvailableApis", "{}")

    assert result.failed is False
    assert "- name: stdfLotInforList" in result.result
    assert "yieldExport" in result.result


@pytest.mark.asyncio
async def test_registry_rejects_unknown_tool_and_bad_arguments():
    catalog = load_api_catalog(REPO_ROOT / "apis")
    registry = build_default_registry(catalog)

    unknown = await registry.execute("springDeleteAll", "{}")
    assert unknown.failed is True
    assert "未知工具" in unknown.result

    bad_json = await registry.execute("listAvailableApis", "{bad")
    assert bad_json.failed is True
    assert "JSON" in bad_json.result

    non_object = await registry.execute("listAvailableApis", "[1,2]")
    assert non_object.failed is True


def test_registry_rejects_duplicate_registration():
    from app.tools.registry import ToolRegistry, ToolSpec

    async def handler(_args):
        return "ok"

    registry = ToolRegistry()
    spec = ToolSpec(name="x", description="", parameters={"type": "object", "properties": {}})
    registry.register(spec, handler)
    with pytest.raises(ValueError, match="重复"):
        registry.register(spec, handler)


def test_truncate_preview_limits_to_limit():
    assert truncate_preview("短文本") == "短文本"
    trimmed = truncate_preview("a" * 600, 500)
    assert len(trimmed) == 500
    assert trimmed.endswith("...")


# ---------------------------------------------------------------- done payload ----


def test_build_done_payload_matches_contract_and_omits_none_fields():
    payload = build_done_payload(ConversationResult(session_id="s", answer="a")).model_dump(exclude_none=True)

    assert set(payload) == {"sessionId", "answer", "appliedMode", "ragHitCount", "ragConfidence", "citations"}
    assert payload["appliedMode"] == "TEXT_ONLY"


def test_build_done_payload_includes_visible_tool_results_as_json():
    result = ConversationResult(
        session_id="s",
        answer="a",
        tool_results=[
            ToolResult(name="callHttpApi", arguments='{"apiName": "x"}', result='{"body": []}', failed=False)
        ],
    )
    payload = build_done_payload(result).model_dump(exclude_none=True)

    assert payload["toolResults"] == [{"apiName": "callHttpApi", "params": {"apiName": "x"}, "response": {"body": []}}]


def test_loop_result_defaults():
    result = LoopResult(answer="a")
    assert result.tool_results == []
    assert result.rounds == 0

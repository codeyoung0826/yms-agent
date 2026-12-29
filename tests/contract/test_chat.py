"""IN-02 对话主链路契约测试（FR-CHAT-001 / FR-CHAT-002 / FR-CHAT-004 / FR-CHAT-005）。

全部使用 FakeLlm/FakeRedisStore 替身，不访问 DeepSeek / Redis。
"""

from __future__ import annotations

import json

import pytest
from app.core.constants import LLM_MAX_TOOL_ROUNDS
from app.llm.client import (
    LlmAuthError,
    LlmError,
    LlmRateLimitError,
    LlmTimeoutError,
    StreamChunk,
    ToolCallDelta,
)
from app.llm.tool_loop import ToolLoopError, run_tool_loop
from tests.fakes import FakeLlm, FakeRedisStore, make_test_client, text_chunks, tool_call_chunks


def parse_sse(body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in body.split("\n\n"):
        if not block.strip():
            continue
        lines = block.split("\n")
        event = next(line[len("event: ") :] for line in lines if line.startswith("event: "))
        data = next(line[len("data: ") :] for line in lines if line.startswith("data: "))
        events.append((event, json.loads(data)))
    return events


def stream_events(client, payload: dict) -> list[tuple[str, dict]]:
    with client.stream("POST", "/api/agent/chat/stream", json=payload) as response:
        assert response.status_code == 200
        body = response.read().decode("utf-8")
    return parse_sse(body)


def test_plain_answer_streams_deltas_and_done_answer(client):
    events = stream_events(client, {"message": "你好"})

    names = [name for name, _ in events]
    assert names == ["status", "session", "delta", "done"]
    assert events[2][1]["delta"] == "你好，我是 YMS 助手。"
    done = events[3][1]
    assert done["answer"] == "你好，我是 YMS 助手。"
    assert done["appliedMode"] == "TEXT_ONLY"
    assert "toolResults" not in done


def test_tool_loop_emits_tool_call_done_delta_and_keeps_result_out_of_done():
    script = [
        tool_call_chunks("listAvailableApis", "{}"),
        text_chunks("共 12 个接口。"),
    ]
    with make_test_client(script) as (client, llm, _services):
        events = stream_events(client, {"message": "有哪些接口？", "sessionId": "tool-session"})

    names = [name for name, _ in events]
    assert names[:2] == ["status", "session"]
    assert names[2:4] == ["tool_call", "tool_done"]
    assert names[-1] == "done"
    assert "delta" in names

    tool_call = events[2][1]
    assert tool_call == {"name": "listAvailableApis", "arguments": "{}"}
    tool_done = events[3][1]
    assert tool_done["name"] == "listAvailableApis"
    assert tool_done["failed"] is False
    assert len(tool_done["result"]) == 500  # SSE 截断 500 字符
    assert "- name: analysisFilterCondition" in tool_done["result"]  # 目录首个接口（按名称排序）

    done = events[-1][1]
    assert done["answer"] == "共 12 个接口。"
    assert "toolResults" not in done  # listAvailableApis 为内部工具，不进 done.toolResults

    # 第二轮模型调用应包含 tool 结果回灌
    assert len(llm.calls) == 2
    second_messages = llm.calls[1]["messages"]
    assert [m["role"] for m in second_messages] == ["system", "user", "assistant", "tool"]
    assert "name: stdfLotInforList" in second_messages[-1]["content"]


def test_delta_buffer_flushes_short_text_before_tool_round_is_discarded():
    script = [
        [
            StreamChunk(content="我先查一下"),
            StreamChunk(tool_call_deltas=[ToolCallDelta(index=0, call_id="c1", name="listAvailableApis", arguments="{}")]),
        ],
        text_chunks("这是最终回答。"),
    ]
    with make_test_client(script) as (client, _llm, _services):
        events = stream_events(client, {"message": "查接口"})

    deltas = [payload["delta"] for name, payload in events if name == "delta"]
    assert deltas == ["这是最终回答。"]
    assert events[-1][1]["answer"] == "这是最终回答。"


def test_tool_round_limit_emits_error_without_done():
    script = [tool_call_chunks("listAvailableApis", "{}", call_id=f"c{i}") for i in range(LLM_MAX_TOOL_ROUNDS + 1)]
    with make_test_client(script) as (client, _llm, _services):
        events = stream_events(client, {"message": "无限工具"})

    names = [name for name, _ in events]
    assert names[-1] == "error"
    assert "done" not in names
    assert "轮次超限" in events[-1][1]["message"]


@pytest.mark.parametrize(
    "error, expected_text",
    [
        (LlmTimeoutError(), "模型响应超时"),
        (LlmAuthError(401), "模型鉴权失败"),
        (LlmRateLimitError(), "模型调用过于频繁"),
        (LlmError("模型服务返回异常状态（500），请稍后重试", http_status=500), "模型服务返回异常状态"),
    ],
)
def test_llm_errors_become_readable_sse_error_and_no_done(error, expected_text):
    with make_test_client([[error]]) as (client, _llm, _services):
        events = stream_events(client, {"message": "触发错误"})

    names = [name for name, _ in events]
    assert names[-1] == "error"
    assert "done" not in names
    assert expected_text in events[-1][1]["message"]


def test_unexpected_exception_becomes_generic_sse_error():
    with make_test_client([[RuntimeError("boom")]]) as (client, _llm, _services):
        events = stream_events(client, {"message": "异常"})

    assert events[-1][0] == "error"
    assert events[-1][1]["message"] == "对话流中断，请稍后重试"
    assert "done" not in [name for name, _ in events]


@pytest.mark.parametrize(
    "error, expected_text, status",
    [
        (LlmTimeoutError(), "模型响应超时", 502),
        (LlmAuthError(401), "模型鉴权失败", 502),
    ],
)
def test_detail_returns_structured_error_on_llm_failure(error, expected_text, status):
    with make_test_client([[error]]) as (client, _llm, _services):
        response = client.post("/api/agent/chat/detail", json={"message": "触发错误"})

    assert response.status_code == status
    body = response.json()
    assert body["code"] == "DOWNSTREAM_ERROR"
    assert expected_text in body["message"]


def test_detail_returns_full_chat_detail_result(client):
    response = client.post("/api/agent/chat/detail", json={"message": "你好", "sessionId": "detail-1"})

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"sessionId", "answer", "termHit", "termHitCount", "ragHitCount", "citations"}
    assert body["sessionId"] == "detail-1"
    assert body["answer"] == "你好，我是 YMS 助手。"
    assert body["termHit"] is False
    assert body["termHitCount"] == 0
    assert body["ragHitCount"] == 0
    assert body["citations"] == []


def test_detail_generates_uuid_session_id_when_missing(client):
    response = client.post("/api/agent/chat/detail", json={"message": "你好"})

    session_id = response.json()["sessionId"]
    assert len(session_id) == 36
    assert session_id.count("-") == 4


def test_each_turn_clears_memory_at_start_and_end():
    redis = FakeRedisStore(memory={"s-mem": [{"role": "user", "content": "旧消息"}]})
    with make_test_client([text_chunks("第一轮回答")], redis=redis) as (client, _llm, _services):
        events = stream_events(client, {"message": "第一轮", "sessionId": "s-mem"})

    assert events[-1][0] == "done"
    assert redis.cleared.count("s-mem") == 2  # 开始清一次 + 结束清一次
    assert redis.memory == {}


def test_two_turns_on_same_session_do_not_share_state():
    script = [text_chunks("第一轮回答"), text_chunks("第二轮回答")]
    with make_test_client(script) as (client, _llm, services):
        first = stream_events(client, {"message": "第一轮", "sessionId": "s-1"})
        second = stream_events(client, {"message": "第二轮", "sessionId": "s-1"})

    assert first[-1][1]["answer"] == "第一轮回答"
    assert second[-1][1]["answer"] == "第二轮回答"
    # 第二轮消息序列不包含第一轮内容
    assert services.memory._store.cleared.count("s-1") == 4  # noqa: SLF001
    assert all(
        "第一轮回答" not in str(message.get("content", ""))
        for call in _llm.calls
        for message in call["messages"]
        if isinstance(message, dict)
    )


def test_redis_failure_is_degraded_not_fatal():
    class BrokenRedis(FakeRedisStore):
        async def ping(self) -> bool:
            return False

        async def get_chat_memory(self, session_id: str):
            raise OSError("redis down")

        async def save_chat_memory(self, session_id: str, messages):
            raise OSError("redis down")

        async def clear_chat_memory(self, session_id: str) -> None:
            raise OSError("redis down")

    broken = BrokenRedis()
    with make_test_client([text_chunks("仍可回答")], redis=broken) as (client, _llm, _services):
        assert client.get("/actuator/health").status_code == 503
        events = stream_events(client, {"message": "你好"})

    assert events[-1][0] == "done"
    assert events[-1][1]["answer"] == "仍可回答"


def test_detail_timeout_returns_502(monkeypatch):
    import app.chat.detail as detail_module

    monkeypatch.setattr(detail_module, "LLM_DETAIL_TIMEOUT_SECONDS", 0.01)
    with make_test_client([text_chunks("慢回答")], delay=0.05) as (client, _llm, _services):
        response = client.post("/api/agent/chat/detail", json={"message": "慢"})

    assert response.status_code == 502
    body = response.json()
    assert body["code"] == "DOWNSTREAM_ERROR"
    assert "超时" in body["message"]


def test_stream_total_timeout_emits_error_without_done(monkeypatch):
    import app.chat.orchestration as orchestration_module

    monkeypatch.setattr(orchestration_module, "LLM_STREAM_TIMEOUT_SECONDS", 0.01)
    with make_test_client([text_chunks("慢回答")], delay=0.05) as (client, _llm, _services):
        events = stream_events(client, {"message": "慢"})

    names = [name for name, _ in events]
    assert names[-1] == "error"
    assert "done" not in names
    assert "超时" in events[-1][1]["message"]


@pytest.mark.asyncio
async def test_run_tool_loop_returns_answer_without_tools():
    from app.tools.registry import ToolRegistry

    llm = FakeLlm([text_chunks("纯文本")])
    emitted: list[tuple[str, dict]] = []

    async def emit(event: str, payload: dict) -> None:
        emitted.append((event, payload))

    result = await run_tool_loop(llm=llm, tools=ToolRegistry(), messages=[], emit=emit)

    assert result.answer == "纯文本"
    assert [name for name, _ in emitted] == ["delta"]
    assert llm.calls[0]["tools"] is None or llm.calls[0]["tools"] == []


@pytest.mark.asyncio
async def test_run_tool_loop_handles_unknown_tool_as_failed_result():
    from app.routing.api_catalog import load_api_catalog
    from app.tools.registry import build_default_registry

    catalog = load_api_catalog(__import__("pathlib").Path("apis"))
    tools = build_default_registry(catalog)
    llm = FakeLlm([tool_call_chunks("noSuchTool", "{}"), text_chunks("完成")])
    emitted: list[tuple[str, dict]] = []

    async def emit(event: str, payload: dict) -> None:
        emitted.append((event, payload))

    result = await run_tool_loop(llm=llm, tools=tools, messages=[], emit=emit)

    assert result.answer == "完成"
    tool_done = next(payload for name, payload in emitted if name == "tool_done")
    assert tool_done["failed"] is True
    assert "未知工具" in tool_done["result"]


@pytest.mark.asyncio
async def test_run_tool_loop_raises_when_rounds_exhausted():
    from app.tools.registry import ToolRegistry, ToolSpec

    async def handler(_args: dict) -> str:
        return "ok"

    registry = ToolRegistry()
    registry.register(
        ToolSpec(name="loopForever", description="", parameters={"type": "object", "properties": {}}),
        handler,
    )
    llm = FakeLlm([tool_call_chunks("loopForever", "{}") for _ in range(LLM_MAX_TOOL_ROUNDS + 1)])

    async def emit(_event: str, _payload: dict) -> None:
        return None

    with pytest.raises(ToolLoopError):
        await run_tool_loop(llm=llm, tools=registry, messages=[], emit=emit)


def test_stream_closes_cleanly_and_clears_memory():
    """正常读完流后，生成器退出并完成记忆清理。"""
    redis = FakeRedisStore()
    with make_test_client([text_chunks("a", "b")], redis=redis) as (client, _llm, _services):
        with client.stream("POST", "/api/agent/chat/stream", json={"message": "hi", "sessionId": "s-disc"}) as response:
            assert response.status_code == 200
            body = response.read().decode("utf-8")
        assert "event: done" in body
        assert redis.cleared.count("s-disc") == 2


def test_done_payload_excludes_internal_tools():
    from app.chat.orchestration import ConversationResult, build_done_payload
    from app.tools.registry import ToolResult

    result = ConversationResult(
        session_id="s",
        answer="a",
        tool_results=[
            ToolResult(name="listAvailableApis", arguments="{}", result="x", failed=False),
            ToolResult(name="stdfLotInforList", arguments='{"lotId":"A"}', result='{"body":[]}', failed=False),
        ],
    )
    payload = build_done_payload(result).model_dump(exclude_none=True)

    assert payload["toolResults"] == [
        {"apiName": "stdfLotInforList", "params": {"lotId": "A"}, "response": {"body": []}}
    ]


def test_tool_events_ordered_without_heartbeats():
    script = [tool_call_chunks("listAvailableApis", "{}"), text_chunks("回答")]
    with (
        make_test_client(script) as (client, _llm, _services),
        client.stream("POST", "/api/agent/chat/stream", json={"message": "接口"}) as response,
    ):
        body = response.read().decode("utf-8")

    for line in body.split("\n"):
        assert not line.startswith(":")
    names = [ev for ev, _ in parse_sse(body)]
    assert names.index("tool_call") < names.index("tool_done") < names.index("done")

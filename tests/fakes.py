"""测试替身：不访问 DeepSeek / Redis 的确定性实现。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from app.chat.memory import ChatMemory
from app.chat.services import AppServices
from app.core.config import Settings
from app.llm.client import StreamChunk, ToolCallDelta
from app.llm.prompts import load_prompts
from app.main import create_app
from app.routing.api_catalog import load_api_catalog
from app.tools.registry import ToolRegistry, build_default_registry
from fastapi.testclient import TestClient


@dataclass
class FakeRedisStore:
    """内存版 RedisStore；记录调用便于断言记忆清理。"""

    memory: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    cleared: list[str] = field(default_factory=list)
    ping_result: bool = True

    async def ping(self) -> bool:
        return self.ping_result

    async def get_chat_memory(self, session_id: str) -> list[dict[str, Any]]:
        return list(self.memory.get(session_id, []))

    async def save_chat_memory(self, session_id: str, messages: list[dict[str, Any]]) -> None:
        self.memory[session_id] = list(messages)

    async def clear_chat_memory(self, session_id: str) -> None:
        self.cleared.append(session_id)
        self.memory.pop(session_id, None)

    async def close(self) -> None:
        return None


class FakeLlm:
    """按脚本逐轮产出流式分片的模型替身。

    ``script`` 中每个元素是一轮的增量列表；脚本耗尽后重复最后一轮（便于会话级夹具稳定）。
    """

    def __init__(self, script: list[list[Any]] | None = None, *, delay: float = 0.0) -> None:
        self.script = [list(round_chunks) for round_chunks in (script or [[]])]
        self.calls: list[dict[str, Any]] = []
        self.closed = False
        self.delay = delay
        self._cursor = 0

    async def stream_chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[StreamChunk]:
        self.calls.append({"messages": list(messages), "tools": list(tools or [])})
        index = min(self._cursor, len(self.script) - 1)
        self._cursor += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        for chunk in self.script[index]:
            if isinstance(chunk, BaseException):
                raise chunk
            yield chunk

    async def close(self) -> None:
        self.closed = True


def text_chunks(*texts: str) -> list[StreamChunk]:
    return [StreamChunk(content=text) for text in texts]


def tool_call_chunks(name: str, arguments: str, call_id: str = "call_1") -> list[StreamChunk]:
    return [
        StreamChunk(tool_call_deltas=[ToolCallDelta(index=0, call_id=call_id, name=name, arguments="")]),
        StreamChunk(tool_call_deltas=[ToolCallDelta(index=0, arguments=arguments)]),
        StreamChunk(finish_reason="tool_calls"),
    ]


def build_test_services(
    *,
    llm: FakeLlm | None = None,
    redis: FakeRedisStore | None = None,
) -> AppServices:
    """用仓库内的真实 Prompt/API 资产 + 替身 LLM/Redis 组装服务。"""
    settings = Settings(_env_file=None)
    prompts = load_prompts(settings.app_prompt_dir)
    api_catalog = load_api_catalog(settings.app_api_catalog_dir)
    tools: ToolRegistry = build_default_registry(api_catalog)
    redis_store = redis or FakeRedisStore()
    return AppServices(
        settings=settings,
        prompts=prompts,
        api_catalog=api_catalog,
        llm=llm or FakeLlm([text_chunks("你好，我是 YMS 助手。")]),  # type: ignore[arg-type]
        tools=tools,
        redis=redis_store,  # type: ignore[arg-type]
        memory=ChatMemory(redis_store),  # type: ignore[arg-type]
    )


@contextmanager
def make_test_client(
    script: list[list[Any]] | None = None,
    *,
    redis: FakeRedisStore | None = None,
    delay: float = 0.0,
):
    """构造独立 TestClient（独立 FakeLlm 脚本），用于多轮/工具调用/错误场景。"""
    llm = FakeLlm(
        script if script is not None else [text_chunks("你好，我是 YMS 助手。")],
        delay=delay,
    )
    services = build_test_services(llm=llm, redis=redis)
    app = create_app(services=services)
    with TestClient(app) as test_client:
        yield test_client, llm, services

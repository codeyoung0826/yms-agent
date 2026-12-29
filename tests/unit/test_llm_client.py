"""DeepSeekClient 单元测试：流式分片归一化、usage 日志、错误映射（不访问网络）。"""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest
from app.core.config import Settings
from app.llm.client import (
    DeepSeekClient,
    LlmAuthError,
    LlmConnectionError,
    LlmRateLimitError,
    LlmServiceError,
    LlmTimeoutError,
    build_messages,
)
from openai import APIConnectionError, APIStatusError, APITimeoutError, AuthenticationError, RateLimitError


def make_client(monkeypatch: pytest.MonkeyPatch, fake_create) -> DeepSeekClient:
    settings = Settings(
        _env_file=None,
        DEEPSEEK_BASE_URL="https://llm.example/v1",
        DEEPSEEK_API_KEY="sk-test-secret",
        DEEPSEEK_MODEL="deepseek-chat",
    )
    client = DeepSeekClient(settings)
    monkeypatch.setattr(client._client.chat.completions, "create", fake_create)  # noqa: SLF001
    return client


def delta(content=None, reasoning=None, tool_calls=None):
    return SimpleNamespace(
        content=content,
        reasoning_content=reasoning,
        tool_calls=tool_calls,
    )


def raw_chunk(content=None, reasoning=None, tool_calls=None, finish=None, usage=None):
    return SimpleNamespace(
        choices=[SimpleNamespace(delta=delta(content, reasoning, tool_calls), finish_reason=finish)],
        usage=usage,
    )


def usage(p=10, c=5, t=15):
    return SimpleNamespace(prompt_tokens=p, completion_tokens=c, total_tokens=t)


class AsyncStream:
    def __init__(self, items=None, error=None):
        self._items = list(items or [])
        self._error = error

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._error is not None:
            raise self._error
        if not self._items:
            raise StopAsyncIteration
        return self._items.pop(0)


@pytest.mark.asyncio
async def test_stream_chat_normalizes_content_reasoning_and_tool_calls(monkeypatch):
    calls = []

    async def fake_create(**kwargs):
        calls.append(kwargs)
        tool_call_1 = SimpleNamespace(index=0, id="call_1", function=SimpleNamespace(name="listAvailableApis", arguments=""))
        tool_call_2 = SimpleNamespace(index=0, id=None, function=SimpleNamespace(name=None, arguments="{}"))
        return AsyncStream(
            [
                raw_chunk(content="你", reasoning="思考"),
                raw_chunk(tool_calls=[tool_call_1]),
                raw_chunk(tool_calls=[tool_call_2], finish="tool_calls", usage=usage()),
            ]
        )

    client = make_client(monkeypatch, fake_create)
    chunks = [chunk async for chunk in client.stream_chat([{"role": "user", "content": "hi"}], tools=[])]

    assert calls[0]["model"] == "deepseek-chat"
    assert calls[0]["stream"] is True
    assert calls[0]["stream_options"] == {"include_usage": True}
    assert calls[0]["tool_choice"] is None  # 无工具时不传 tool_choice
    assert chunks[0].content == "你" and chunks[0].reasoning == "思考"
    assert chunks[1].tool_call_deltas[0].call_id == "call_1"
    assert chunks[1].tool_call_deltas[0].name == "listAvailableApis"
    assert chunks[2].tool_call_deltas[0].arguments == "{}"
    assert chunks[2].finish_reason == "tool_calls"
    await client.close()


@pytest.mark.asyncio
async def test_stream_chat_passes_tools_and_logs_usage_without_content(monkeypatch, caplog):
    async def fake_create(**kwargs):
        return AsyncStream([raw_chunk(content="回答内容", usage=usage(20, 8, 28))])

    client = make_client(monkeypatch, fake_create)
    tools = [{"type": "function", "function": {"name": "listAvailableApis", "parameters": {}}}]
    with caplog.at_level(logging.INFO, logger="yms_agent.llm"):
        chunks = [chunk async for chunk in client.stream_chat([{"role": "user", "content": "hi"}], tools=tools)]
    await client.close()

    assert [chunk.content for chunk in chunks] == ["回答内容"]
    text = "\n".join(record.getMessage() for record in caplog.records)
    assert "promptTokens=20" in text and "totalTokens=28" in text
    assert "回答内容" not in text  # 不打印回答全文
    assert "sk-test-secret" not in text  # 不打印密钥


def httpx_request():
    import httpx

    return httpx.Request("POST", "https://llm.example/v1/chat/completions")


def httpx_response(status: int):
    import httpx

    return httpx.Response(status, request=httpx_request(), json={"error": {"message": "fail"}})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "sdk_error, expected",
    [
        (APITimeoutError(request=httpx_request()), LlmTimeoutError),
        (AuthenticationError("bad", response=httpx_response(401), body=None), LlmAuthError),
        (RateLimitError("limit", response=httpx_response(429), body=None), LlmRateLimitError),
        (APIConnectionError(request=httpx_request()), LlmConnectionError),
    ],
)
async def test_stream_chat_maps_sdk_errors(monkeypatch, sdk_error, expected):
    async def fake_create(**kwargs):
        return AsyncStream(error=sdk_error)

    client = make_client(monkeypatch, fake_create)
    with pytest.raises(expected):
        async for _ in client.stream_chat([{"role": "user", "content": "hi"}]):
            pass
    await client.close()


@pytest.mark.asyncio
async def test_stream_chat_maps_api_status_error(monkeypatch):
    error = APIStatusError("boom", response=httpx_response(503), body=None)

    async def fake_create(**kwargs):
        return AsyncStream(error=error)

    client = make_client(monkeypatch, fake_create)
    with pytest.raises(LlmServiceError, match="503"):
        async for _ in client.stream_chat([{"role": "user", "content": "hi"}]):
            pass
    await client.close()


@pytest.mark.asyncio
async def test_stream_chat_maps_403_to_auth_error(monkeypatch):
    error = APIStatusError("forbidden", response=httpx_response(403), body=None)

    async def fake_create(**kwargs):
        return AsyncStream(error=error)

    client = make_client(monkeypatch, fake_create)
    with pytest.raises(LlmAuthError) as info:
        async for _ in client.stream_chat([{"role": "user", "content": "hi"}]):
            pass
    assert info.value.http_status == 403
    await client.close()


@pytest.mark.asyncio
async def test_stream_chat_wraps_unexpected_errors(monkeypatch):
    async def fake_create(**kwargs):
        raise RuntimeError("unexpected internal detail")

    client = make_client(monkeypatch, fake_create)
    with pytest.raises(LlmServiceError) as info:
        async for _ in client.stream_chat([{"role": "user", "content": "hi"}]):
            pass
    assert "unexpected internal detail" not in info.value.message
    await client.close()


def test_missing_credentials_rejected_without_leaking():
    settings = Settings(_env_file=None)
    with pytest.raises(Exception, match="DEEPSEEK"):
        DeepSeekClient(settings)


def test_build_messages_structure():
    messages = build_messages("系统提示", "用户问题")
    assert messages == [
        {"role": "system", "content": "系统提示"},
        {"role": "user", "content": "用户问题"},
    ]

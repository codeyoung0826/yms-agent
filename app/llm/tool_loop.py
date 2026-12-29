"""工具循环（技术方案 6.2）。

- 首选单次流式调用：边收边发；前 ``LLM_DELTA_BUFFER_CHARS`` 字符先缓冲，
  避免“已输出文本又改走工具”。
- 有工具调用：丢弃本轮未刷出的缓冲文本，只发 ``tool_call`` → 执行 → ``tool_done``，
  再把 assistant tool_calls 与 tool 结果回灌消息序列，进入下一轮。
- 轮次上限 ``LLM_MAX_TOOL_ROUNDS``（8）；超限抛 ``ToolLoopError``。
- 本轮最终模型调用（无工具调用）的文本即 ``done.answer``；已发出的 delta 与之一致。
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.constants import LLM_DELTA_BUFFER_CHARS, LLM_MAX_TOOL_ROUNDS
from app.llm.client import StreamChunk
from app.tools.registry import (
    SSE_TOOL_RESULT_MAX_CHARS,
    ToolRegistry,
    ToolResult,
    truncate_model_visible,
    truncate_preview,
)

_logger = logging.getLogger("yms_agent.tool_loop")

EmitEvent = Callable[[str, Mapping[str, Any]], Awaitable[None]]


class ChatModel(Protocol):
    def stream_chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[StreamChunk]: ...


class ToolLoopError(RuntimeError):
    """工具循环超过最大轮次。"""


@dataclass(slots=True)
class LoopResult:
    answer: str
    tool_results: list[ToolResult] = field(default_factory=list)
    rounds: int = 0


@dataclass(slots=True)
class _PendingCall:
    index: int
    call_id: str = ""
    name: str = ""
    arguments: str = ""


async def run_tool_loop(
    *,
    llm: ChatModel,
    tools: ToolRegistry,
    messages: list[dict[str, Any]],
    emit: EmitEvent,
) -> LoopResult:
    """执行流式工具循环，事件通过 ``emit`` 回调实时发出。"""
    tool_specs = tools.openai_tools()
    tool_results: list[ToolResult] = []
    answer_parts: list[str] = []

    for round_index in range(1, LLM_MAX_TOOL_ROUNDS + 1):
        pending: dict[int, _PendingCall] = {}
        text_buffer: list[str] = []
        round_text: list[str] = []
        emitted = False

        async for chunk in llm.stream_chat(messages, tools=tool_specs or None):
            if chunk.reasoning:
                await emit("thinking", {"delta": chunk.reasoning})
            if chunk.content:
                round_text.append(chunk.content)
                text_buffer.append(chunk.content)
                if emitted or sum(len(item) for item in text_buffer) >= LLM_DELTA_BUFFER_CHARS:
                    await _flush_delta(text_buffer, emit, answer_parts)
                    emitted = True
            for delta in chunk.tool_call_deltas:
                _accumulate_call(pending, delta)

        calls = [call for _, call in sorted(pending.items()) if call.name]
        if not calls:
            if text_buffer:
                await _flush_delta(text_buffer, emit, answer_parts)
            return LoopResult(answer="".join(answer_parts), tool_results=tool_results, rounds=round_index)

        # 有工具调用：丢弃本轮尚未刷出的缓冲文本，只发工具事件
        text_buffer.clear()
        messages.append(
            {
                "role": "assistant",
                "content": "".join(round_text) or None,
                "tool_calls": [
                    {
                        "id": call.call_id or f"call_{round_index}_{call.index}",
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": call.arguments or "{}",
                        },
                    }
                    for call in calls
                ],
            }
        )
        for call in calls:
            arguments = call.arguments or "{}"
            await emit("tool_call", {"name": call.name, "arguments": arguments})
            result = await tools.execute(call.name, arguments)
            tool_results.append(result)
            await emit(
                "tool_done",
                {
                    "name": call.name,
                    "failed": result.failed,
                    "result": truncate_preview(result.result, SSE_TOOL_RESULT_MAX_CHARS),
                },
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.call_id or f"call_{round_index}_{call.index}",
                    "content": truncate_model_visible(result.result),
                }
            )

    raise ToolLoopError("工具调用轮次超限")


async def _flush_delta(
    buffer: list[str],
    emit: EmitEvent,
    answer_parts: list[str],
) -> None:
    if not buffer:
        return
    text = "".join(buffer)
    buffer.clear()
    if not text:
        return
    answer_parts.append(text)
    await emit("delta", {"delta": text})


def _accumulate_call(pending: dict[int, _PendingCall], delta: Any) -> None:
    call = pending.get(delta.index)
    if call is None:
        call = _PendingCall(index=delta.index)
        pending[delta.index] = call
    if delta.call_id and not call.call_id:
        call.call_id = delta.call_id
    if delta.name and not call.name:
        call.name = delta.name
    call.arguments += delta.arguments

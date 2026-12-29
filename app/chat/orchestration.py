"""对话编排（IN-02：对话主链路）。

- 每轮：发 ``status`` → 清空会话记忆 → 工具循环（IN-02 仅 ``listAvailableApis``）→ 清空记忆。
- 流式与同步详情共用 ``run_conversation``；``iter_conversation_events`` 负责实时 SSE 编码。
- 本轮不接短路链/RAG/路由（IN-03+ 接入）；``termHit``/``citations`` 保持默认值。
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from app.chat.memory import ChatMemory
from app.core.constants import LLM_STREAM_TIMEOUT_SECONDS
from app.core.sse import sse_event
from app.llm.client import LlmError, build_messages
from app.llm.prompts import PromptLibrary
from app.llm.tool_loop import ChatModel, LoopResult, ToolLoopError, run_tool_loop
from app.schemas.chat import ChatDonePayload, ResponseMode
from app.tools.registry import INTERNAL_TOOL_NAMES, ToolRegistry, ToolResult

_logger = logging.getLogger("yms_agent.chat.orchestration")

EmitEvent = Callable[[str, Mapping[str, Any]], Awaitable[None]]


@dataclass(slots=True)
class OrchestrationDeps:
    llm: ChatModel
    tools: ToolRegistry
    prompts: PromptLibrary
    memory: ChatMemory


@dataclass(slots=True)
class ConversationResult:
    session_id: str
    answer: str
    tool_results: list[ToolResult] = field(default_factory=list)
    applied_mode: str = ResponseMode.TEXT_ONLY.value


async def run_conversation(
    deps: OrchestrationDeps,
    *,
    session_id: str,
    message: str,
    emit: EmitEvent,
) -> ConversationResult:
    """执行一轮对话：清空记忆 → 发状态 → 工具循环 → 清空记忆。"""
    await deps.memory.begin(session_id)
    try:
        await emit("status", {"stage": "prepare", "message": "正在理解你的问题..."})
        await emit("session", {"sessionId": session_id})
        messages = build_messages(deps.prompts.agent_system, message)
        loop: LoopResult = await run_tool_loop(
            llm=deps.llm,
            tools=deps.tools,
            messages=messages,
            emit=emit,
        )
        return ConversationResult(
            session_id=session_id,
            answer=loop.answer,
            tool_results=loop.tool_results,
        )
    finally:
        await deps.memory.end(session_id)


def build_done_payload(result: ConversationResult) -> ChatDonePayload:
    """把编排结果转成 ``done`` 事件 payload；无工具调用或不含用户可见工具时不输出 ``toolResults``。"""
    tool_payload = [
        {
            "apiName": tool.name,
            "params": _parse_json_or_raw(tool.arguments),
            "response": _parse_json_or_raw(tool.result),
        }
        for tool in result.tool_results
        if tool.name not in INTERNAL_TOOL_NAMES
    ]
    return ChatDonePayload(
        sessionId=result.session_id,
        answer=result.answer,
        appliedMode=result.applied_mode,
        toolResults=tool_payload or None,
        ragHitCount=0,
        ragConfidence=0.0,
        citations=[],
    )


def _parse_json_or_raw(text: str) -> Any:
    try:
        return json.loads(text)
    except (TypeError, json.JSONDecodeError):
        return text


async def iter_conversation_events(
    deps: OrchestrationDeps,
    *,
    session_id: str,
    message: str,
) -> AsyncIterator[bytes]:
    """把编排事件实时编码为 SSE 帧。

    业务阶段在独立任务中执行，事件经队列实时转发；中途出错只发送 ``error``，
    不会再发送 ``done``。客户端断开时取消任务并清理记忆。
    """
    queue: asyncio.Queue[tuple[str, Mapping[str, Any]] | None] = asyncio.Queue()

    async def emit(event: str, payload: Mapping[str, Any]) -> None:
        await queue.put((event, payload))

    async def worker() -> None:
        try:
            async with asyncio.timeout(LLM_STREAM_TIMEOUT_SECONDS):
                result = await run_conversation(deps, session_id=session_id, message=message, emit=emit)
            await queue.put(("done", build_done_payload(result).model_dump(exclude_none=True)))
        except TimeoutError:
            await queue.put(("error", {"message": "对话处理超时，请稍后重试"}))
        except LlmError as exc:
            await queue.put(("error", {"message": exc.message}))
        except ToolLoopError as exc:
            await queue.put(("error", {"message": str(exc)}))
        except Exception:  # noqa: BLE001 - SSE 流内异常以契约 error 收尾
            _logger.exception("chat stream failed", extra={"event": "chat_stream_failed"})
            await queue.put(("error", {"message": "对话流中断，请稍后重试"}))
        finally:
            await queue.put(None)

    task = asyncio.create_task(worker())
    try:
        while True:
            item = await queue.get()
            if item is None:
                break
            event, payload = item
            yield sse_event(event, payload)
    finally:
        if not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

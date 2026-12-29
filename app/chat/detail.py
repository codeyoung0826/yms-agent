"""同步详情对话（FR-CHAT-002 / 技术方案 4.5）。

- 校验、清空本轮记忆（由 ``run_conversation`` 统一完成），走与流式相同的编排链路；
- 不流式、不触发短路链（IN-02 尚未接入短路链）；
- 总超时 ``LLM_DETAIL_TIMEOUT_SECONDS``（120s），超时抛 ``DetailError``，由路由层映射 502。
- IN-02 未接入术语/RAG，``termHit``/``ragHitCount``/``citations`` 保持默认值。
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from app.chat.orchestration import OrchestrationDeps, run_conversation
from app.core.constants import LLM_DETAIL_TIMEOUT_SECONDS
from app.llm.client import LlmError
from app.schemas.chat import ChatDetailResult

EmitEvent = Callable[[str, Mapping[str, Any]], Awaitable[None]]


class DetailError(RuntimeError):
    """同步详情对话失败；消息可直接展示给用户，由路由层映射为 502。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


async def _noop_emit(_event: str, _payload: Mapping[str, Any]) -> None:
    return None


async def run_detail(
    deps: OrchestrationDeps,
    *,
    session_id: str,
    message: str,
    emit: EmitEvent | None = None,
) -> ChatDetailResult:
    """同步执行一轮对话并返回 ``ChatDetailResult``。"""
    try:
        async with asyncio.timeout(LLM_DETAIL_TIMEOUT_SECONDS):
            result = await run_conversation(
                deps,
                session_id=session_id,
                message=message,
                emit=emit or _noop_emit,
            )
    except TimeoutError:
        raise DetailError("对话处理超时，请稍后重试") from None
    except LlmError as exc:
        raise DetailError(exc.message) from None
    return ChatDetailResult(
        sessionId=result.session_id,
        answer=result.answer,
        termHit=False,
        termHitCount=0,
        ragHitCount=0,
        citations=[],
    )

"""对话路由（FR-CHAT-001 / FR-CHAT-002）。

IN-01 只打通 SSE 空跑：``status → session → done``，不接入对话编排；
``/chat/detail`` 在 IN-02 实现。
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.api.scaffold import not_implemented
from app.core.sse import sse_event, sse_headers
from app.schemas.chat import ChatDonePayload, ChatRequest

_logger = logging.getLogger("yms_agent.chat")
router = APIRouter(prefix="/chat", tags=["chat"])


async def _scaffold_stream(session_id: str) -> AsyncIterator[bytes]:
    """IN-01 空跑流：仅验证 SSE 编码、事件顺序与响应头。

    已建立流之后的异常以 ``error`` 事件收尾，且不再发送 ``done``。
    """
    try:
        yield sse_event("status", {"stage": "prepare", "message": "正在准备对话…"})
        yield sse_event("session", {"sessionId": session_id})
        done = ChatDonePayload(sessionId=session_id, answer="")
        yield sse_event("done", done.model_dump(exclude_none=True))
    except Exception:  # noqa: BLE001 - 流内异常转为契约 error 事件
        _logger.exception("chat stream failed", extra={"event": "chat_stream_failed"})
        yield sse_event("error", {"message": "对话流中断，请稍后重试"})


@router.post("/stream", summary="流式对话（SSE）")
async def chat_stream(payload: ChatRequest) -> StreamingResponse:
    session_id = payload.sessionId or str(uuid.uuid4())
    return StreamingResponse(_scaffold_stream(session_id), headers=sse_headers())


@router.post("/detail", summary="同步详情对话")
async def chat_detail(payload: ChatRequest) -> None:
    not_implemented("IN-02")

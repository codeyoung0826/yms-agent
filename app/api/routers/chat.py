"""对话路由（FR-CHAT-001 / FR-CHAT-002）。

- ``/chat/stream``：SSE 流式对话，接入 IN-02 真实编排（DeepSeek + listAvailableApis 工具循环）。
- ``/chat/detail``：同步详情对话，与流式共用编排链路，总超时 120s；失败映射 502 ``DOWNSTREAM_ERROR``。
- 已建立流之后的异常以 ``error`` 事件收尾，且不再发送 ``done``。
"""

from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.api.errors import ApiError
from app.chat.detail import DetailError, run_detail
from app.chat.orchestration import iter_conversation_events
from app.chat.services import AppServices
from app.core.sse import sse_headers
from app.schemas.chat import ChatDetailResult, ChatRequest
from app.schemas.errors import ErrorCode

_logger = logging.getLogger("yms_agent.chat")
router = APIRouter(prefix="/chat", tags=["chat"])


def _services(request: Request) -> AppServices:
    return request.app.state.services


@router.post("/stream", summary="流式对话（SSE）")
async def chat_stream(payload: ChatRequest, request: Request) -> StreamingResponse:
    session_id = payload.sessionId or str(uuid.uuid4())
    deps = _services(request).orchestration_deps()
    return StreamingResponse(
        iter_conversation_events(deps, session_id=session_id, message=payload.message),
        headers=sse_headers(),
    )


@router.post("/detail", summary="同步详情对话")
async def chat_detail(payload: ChatRequest, request: Request) -> ChatDetailResult:
    session_id = payload.sessionId or str(uuid.uuid4())
    try:
        return await run_detail(
            _services(request).orchestration_deps(),
            session_id=session_id,
            message=payload.message,
        )
    except DetailError as exc:
        raise ApiError(502, ErrorCode.DOWNSTREAM_ERROR, exc.message) from None

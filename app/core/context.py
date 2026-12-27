"""请求上下文与 Trace 中间件（SRS 3.5 / FR-CHAT-007 / FR-OPS-002）。

- 解析 ``X-Trace-Id`` / ``traceId`` / ``X-B3-TraceId`` 等别名，缺失生成 UUID。
- 写入 contextvar，日志 filter 自动注入；响应头回写 ``X-Trace-Id``。
- 使用纯 ASGI 中间件（不启用 BaseHTTPMiddleware），保证 SSE 流式响应期间
  contextvar 仍然可见，且不额外拆任务。
- 请求结束（含流式结束）清理 contextvar，避免协程复用污染。
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from contextvars import ContextVar, Token
from dataclasses import dataclass, field

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.constants import (
    CONTEXT_VALUE_MAX_LENGTH,
    SESSION_HEADER_ALIASES,
    SLOW_REQUEST_THRESHOLD_MS,
    TENANT_HEADER_ALIASES,
    TRACE_HEADER_ALIASES,
    USER_HEADER_ALIASES,
)

_logger = logging.getLogger("yms_agent.access")

_SAFE_VALUE = re.compile(r"[^A-Za-z0-9._:@\-]")
_MISSING = "-"


@dataclass(slots=True)
class RequestContext:
    """单次请求的链路上下文。``authorization`` 不参与 repr/日志。"""

    trace_id: str
    session_id: str | None = None
    user_id: str | None = None
    tenant_id: str | None = None
    authorization: str | None = field(default=None, repr=False)


_request_ctx: ContextVar[RequestContext | None] = ContextVar("yms_request_ctx", default=None)


def get_request_context() -> RequestContext | None:
    return _request_ctx.get()


def current_trace_id() -> str | None:
    ctx = _request_ctx.get()
    return ctx.trace_id if ctx else None


def bind_request_context(ctx: RequestContext) -> Token[RequestContext | None]:
    """绑定上下文（后续 httpx 注入、后台任务透传复用）。"""
    return _request_ctx.set(ctx)


def reset_request_context(token: Token[RequestContext | None]) -> None:
    _request_ctx.reset(token)


def _clean_header_value(value: str | None) -> str | None:
    """清洗外部传入的头值：限制字符集与长度，防止日志/响应头注入。"""
    if not value:
        return None
    cleaned = _SAFE_VALUE.sub("", value.strip())[:CONTEXT_VALUE_MAX_LENGTH]
    return cleaned or None


def _pick(headers: Headers, aliases: tuple[str, ...]) -> str | None:
    for name in aliases:
        value = _clean_header_value(headers.get(name))
        if value:
            return value
    return None


def build_request_context(scope: Scope) -> RequestContext:
    headers = Headers(scope=scope)
    trace_id = _pick(headers, TRACE_HEADER_ALIASES) or str(uuid.uuid4())
    return RequestContext(
        trace_id=trace_id,
        session_id=_pick(headers, SESSION_HEADER_ALIASES),
        user_id=_pick(headers, USER_HEADER_ALIASES),
        tenant_id=_pick(headers, TENANT_HEADER_ALIASES),
        authorization=headers.get("authorization"),
    )


class TraceMiddleware:
    """最外层 HTTP 中间件：上下文 + 响应头 + 访问日志 + 慢请求 WARN。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        ctx = build_request_context(scope)
        token = bind_request_context(ctx)
        started = time.perf_counter()
        status_code = 0
        error_name: str | None = None

        async def send_with_trace(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                MutableHeaders(scope=message)["X-Trace-Id"] = ctx.trace_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_trace)
        except Exception as exc:  # noqa: BLE001 - 记录后原样抛出，交给上层服务器
            error_name = type(exc).__name__
            raise
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            extra: dict[str, object] = {
                "method": scope.get("method", ""),
                "path": scope.get("path", ""),
                "status": status_code or 500,
                "durationMs": duration_ms,
                "traceId": ctx.trace_id,
            }
            if error_name:
                extra["errorCode"] = error_name
            if duration_ms > SLOW_REQUEST_THRESHOLD_MS:
                _logger.warning("request completed (slow)", extra=extra)
            else:
                _logger.info("request completed", extra=extra)
            reset_request_context(token)


def context_log_fields() -> dict[str, str]:
    """日志 filter 复用的上下文字段。"""
    ctx = _request_ctx.get()
    if ctx is None:
        return {
            "traceId": _MISSING,
            "sessionId": _MISSING,
            "userId": _MISSING,
            "tenantId": _MISSING,
        }
    return {
        "traceId": ctx.trace_id,
        "sessionId": ctx.session_id or _MISSING,
        "userId": ctx.user_id or _MISSING,
        "tenantId": ctx.tenant_id or _MISSING,
    }

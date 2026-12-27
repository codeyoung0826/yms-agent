"""Trace 中间件（SRS 3.5 / FR-CHAT-007 / FR-OPS-002）。

- 使用纯 ASGI 中间件（不启用 BaseHTTPMiddleware），保证 SSE 流式响应期间
  contextvar 仍然可见，且不额外拆任务。
- 绑定请求上下文、回写响应头 ``X-Trace-Id``、输出访问日志（>1000ms 记 WARN）。
- 请求结束（含流式结束）清理 contextvar，避免协程复用污染。
- 依赖方向：本模块只依赖 ``app.core``，``app.core`` 不反向依赖本模块。
"""

from __future__ import annotations

import logging
import time

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.constants import SLOW_REQUEST_THRESHOLD_MS
from app.core.context import (
    bind_request_context,
    build_request_context,
    reset_request_context,
)

_logger = logging.getLogger("yms_agent.access")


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

"""API 层中间件。

``JsonContentTypeMiddleware``：对写请求强制 ``application/json``，
不符合时返回 400 契约中的 415 ``UNSUPPORTED_MEDIA_TYPE``（SRS 3.4）。
空 body（Content-Length: 0）放行，交给参数校验返回 400。
"""

from __future__ import annotations

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.errors import build_error_response
from app.core.constants import ErrorCode

_JSON_METHODS = frozenset({"POST", "PUT", "PATCH"})
_JSON_CONTENT_TYPE = "application/json"


class JsonContentTypeMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in _JSON_METHODS:
            headers = Headers(scope=scope)
            content_type = (headers.get("content-type") or "").split(";")[0].strip().lower()
            content_length = headers.get("content-length")
            if content_type and content_type != _JSON_CONTENT_TYPE and content_length != "0":
                response = build_error_response(
                    415,
                    ErrorCode.UNSUPPORTED_MEDIA_TYPE,
                    "Content-Type must be application/json",
                    scope.get("path", ""),
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)

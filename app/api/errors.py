"""统一错误响应（SRS 3.4 / FR-CHAT-006）。

- 对外只暴露 10 个契约错误码（占位端点临时使用 ``NOT_IMPLEMENTED``，见 constants）。
- 不返回堆栈、SQL、内部类名、下游敏感信息。
- ``timestamp`` 为带 +08:00（配置时区）的 ISO8601；``traceId`` 取上下文，缺失则生成。
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

import orjson
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import get_settings
from app.core.constants import ErrorCode
from app.core.context import current_trace_id
from app.core.timeutil import now_iso
from app.schemas.common import ErrorResponse

_logger = logging.getLogger("yms_agent.error")


class ApiError(Exception):
    """业务/框架错误，由统一处理器转换为 ``ErrorResponse``。"""

    def __init__(self, status_code: int, code: ErrorCode, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def build_error_response(
    status_code: int,
    code: ErrorCode,
    message: str,
    path: str,
    headers: dict[str, str] | None = None,
) -> Response:
    payload = ErrorResponse(
        code=code.value,
        message=message,
        path=path,
        traceId=current_trace_id() or str(uuid.uuid4()),
        timestamp=now_iso(get_settings().tz),
    )
    return Response(
        content=orjson.dumps(payload.model_dump()),
        media_type="application/json",
        status_code=status_code,
        headers=headers,
    )


_HTTP_CODE_BY_STATUS: dict[int, ErrorCode] = {
    400: ErrorCode.BAD_REQUEST,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
    415: ErrorCode.UNSUPPORTED_MEDIA_TYPE,
    422: ErrorCode.VALIDATION_ERROR,
    502: ErrorCode.DOWNSTREAM_ERROR,
}

_DEFAULT_MESSAGES: dict[int, str] = {
    400: "Bad Request",
    404: "Not Found",
    405: "Method Not Allowed",
    415: "Unsupported Media Type",
    422: "Validation Error",
}


def _format_field_error(error: dict[str, Any]) -> str:
    loc = error.get("loc") or ()
    field = ".".join(str(part) for part in loc[1:]) or "request"
    message = str(error.get("msg", "invalid request")).removeprefix("Value error, ")
    return f"{field}: {message}"


def _classify_validation(error: dict[str, Any]) -> tuple[ErrorCode, str]:
    error_type = str(error.get("type", ""))
    loc = error.get("loc") or ()
    source = str(loc[0]) if loc else ""

    if error_type == "json_invalid":
        return ErrorCode.INVALID_REQUEST_BODY, "Request body is not valid JSON"
    if source == "query" and error_type == "missing":
        field = ".".join(str(part) for part in loc[1:]) or "query"
        return ErrorCode.MISSING_PARAMETER, f"缺少必需参数：{field}"
    if error_type.endswith("_parsing") or error_type.endswith("_type"):
        return ErrorCode.INVALID_PARAMETER_TYPE, _format_field_error(error)
    return ErrorCode.VALIDATION_ERROR, _format_field_error(error)


async def _handle_api_error(request: Request, exc: ApiError) -> Response:
    return build_error_response(exc.status_code, exc.code, exc.message, request.url.path)


async def _handle_validation_error(request: Request, exc: RequestValidationError) -> Response:
    errors = exc.errors()
    code, message = _classify_validation(errors[0]) if errors else (ErrorCode.VALIDATION_ERROR, "Validation Error")
    return build_error_response(400, code, message, request.url.path)


async def _handle_http_exception(request: Request, exc: StarletteHTTPException) -> Response:
    status_code = exc.status_code
    detail = exc.detail if isinstance(exc.detail, str) else ""
    if status_code == 400 and "error parsing the body" in detail.lower():
        # 非 UTF-8 / 无法解析的请求体与非法 JSON 同义，按契约归为 INVALID_REQUEST_BODY
        return build_error_response(
            400,
            ErrorCode.INVALID_REQUEST_BODY,
            "Request body is not valid JSON",
            request.url.path,
        )
    code = _HTTP_CODE_BY_STATUS.get(status_code)
    if code is None:
        code = ErrorCode.INTERNAL_ERROR if status_code >= 500 else ErrorCode.BAD_REQUEST
    if status_code == 422:
        # FastAPI 默认 422；对外契约统一为 400 VALIDATION_ERROR
        status_code = 400
    message = _DEFAULT_MESSAGES.get(status_code)
    if message is None and isinstance(exc.detail, str):
        message = exc.detail
    return build_error_response(
        status_code,
        code,
        message or code.value,
        request.url.path,
        headers=dict(exc.headers) if exc.headers else None,
    )


async def _handle_unexpected_error(request: Request, exc: Exception) -> Response:
    _logger.exception("unhandled exception", extra={"event": "unhandled_error"})
    return build_error_response(
        500,
        ErrorCode.INTERNAL_ERROR,
        "Internal Server Error",
        request.url.path,
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _handle_api_error)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _handle_validation_error)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, _handle_unexpected_error)  # type: ignore[arg-type]

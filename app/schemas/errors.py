"""错误码契约（SRS 3.4：10 个对外错误码）。

来源：`docs/requirements/FINAL-SRS-YMS-Agent-v1.0.md` 3.4。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final


class ErrorCode(StrEnum):
    """对外错误码。

    前 10 个为 SRS 固定契约，不得增删或改名。
    ``NOT_IMPLEMENTED`` 仅用于 IN-01 骨架期的占位端点，属于开发脚手架，
    必须在对应迭代落地后移除，不得进入正式对外契约。
    """

    VALIDATION_ERROR = "VALIDATION_ERROR"
    BAD_REQUEST = "BAD_REQUEST"
    MISSING_PARAMETER = "MISSING_PARAMETER"
    INVALID_PARAMETER_TYPE = "INVALID_PARAMETER_TYPE"
    INVALID_REQUEST_BODY = "INVALID_REQUEST_BODY"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    DOWNSTREAM_ERROR = "DOWNSTREAM_ERROR"
    INTERNAL_ERROR = "INTERNAL_ERROR"

    # 脚手架专用，SRS 契约之外（见类文档）
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"


SRS_ERROR_CODES: Final[frozenset[ErrorCode]] = frozenset(
    {
        ErrorCode.VALIDATION_ERROR,
        ErrorCode.BAD_REQUEST,
        ErrorCode.MISSING_PARAMETER,
        ErrorCode.INVALID_PARAMETER_TYPE,
        ErrorCode.INVALID_REQUEST_BODY,
        ErrorCode.NOT_FOUND,
        ErrorCode.METHOD_NOT_ALLOWED,
        ErrorCode.UNSUPPORTED_MEDIA_TYPE,
        ErrorCode.DOWNSTREAM_ERROR,
        ErrorCode.INTERNAL_ERROR,
    }
)

ERROR_HTTP_STATUS: Final[dict[ErrorCode, int]] = {
    ErrorCode.VALIDATION_ERROR: 400,
    ErrorCode.BAD_REQUEST: 400,
    ErrorCode.MISSING_PARAMETER: 400,
    ErrorCode.INVALID_PARAMETER_TYPE: 400,
    ErrorCode.INVALID_REQUEST_BODY: 400,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.METHOD_NOT_ALLOWED: 405,
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: 415,
    ErrorCode.DOWNSTREAM_ERROR: 502,
    ErrorCode.INTERNAL_ERROR: 500,
    ErrorCode.NOT_IMPLEMENTED: 501,
}

"""契约常量单元测试：错误码集合、SSE 事件集合、HTTP 映射。"""

from __future__ import annotations

from app.schemas.errors import ERROR_HTTP_STATUS, SRS_ERROR_CODES, ErrorCode
from app.schemas.sse import SSE_EVENT_NAMES


def test_srs_has_exactly_ten_error_codes():
    assert len(SRS_ERROR_CODES) == 10


def test_scaffold_code_is_outside_contract():
    assert ErrorCode.NOT_IMPLEMENTED not in SRS_ERROR_CODES


def test_error_http_status_matches_contract():
    expected = {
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
    }

    for code, status in expected.items():
        assert ERROR_HTTP_STATUS[code] == status


def test_contract_has_eight_sse_events():
    assert {
        "status",
        "thinking",
        "session",
        "tool_call",
        "tool_done",
        "delta",
        "done",
        "error",
    } == SSE_EVENT_NAMES

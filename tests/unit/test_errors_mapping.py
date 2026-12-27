"""错误分类单元测试：JSON/缺参/类型/业务校验映射。"""

from __future__ import annotations

from app.api.errors import _classify_validation
from app.core.constants import ErrorCode


def test_json_invalid_maps_to_invalid_request_body():
    code, message = _classify_validation({"type": "json_invalid", "loc": ("body", 0)})

    assert code is ErrorCode.INVALID_REQUEST_BODY
    assert "JSON" in message


def test_missing_query_param_maps_to_missing_parameter():
    code, message = _classify_validation({"type": "missing", "loc": ("query", "query"), "msg": "Field required"})

    assert code is ErrorCode.MISSING_PARAMETER
    assert "query" in message


def test_type_parsing_maps_to_invalid_parameter_type():
    code, _ = _classify_validation({"type": "int_parsing", "loc": ("query", "page"), "msg": "bad int"})

    assert code is ErrorCode.INVALID_PARAMETER_TYPE


def test_value_error_maps_to_validation_error_with_clean_message():
    code, message = _classify_validation(
        {
            "type": "value_error",
            "loc": ("body", "message"),
            "msg": "Value error, message cannot be blank",
        }
    )

    assert code is ErrorCode.VALIDATION_ERROR
    assert message == "message: message cannot be blank"

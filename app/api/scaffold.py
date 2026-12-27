"""IN-01 骨架期占位端点。

这些端点已按 SRS 路径/方法注册，但业务实现在后续迭代交付。
调用时返回 501 ``NOT_IMPLEMENTED``，并在消息中标注计划迭代，
便于人工验证区分“未实现”与“内部故障”。

注意：``NOT_IMPLEMENTED`` 不属于 SRS 的 10 个对外错误码，仅作开发脚手架；
对应迭代落地时必须移除本模块。
"""

from __future__ import annotations

from typing import NoReturn

from app.api.errors import ApiError
from app.schemas.errors import ErrorCode


def not_implemented(planned_iteration: str) -> NoReturn:
    raise ApiError(
        status_code=501,
        code=ErrorCode.NOT_IMPLEMENTED,
        message=f"端点尚未实现，计划在 {planned_iteration} 接入",
    )

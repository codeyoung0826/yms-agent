"""日志配置（技术方案 12.1 / BR-OPS-004）。

字段：timestamp level traceId sessionId userId tenantId method path status durationMs event tool apiName errorCode。

- 输出到 stdout，key=value 风格，便于 grep 与 journald 收集。
- 禁止打印 Authorization、Prompt 全文、完整业务数据、密钥。
- 慢请求 >1000ms 由 TraceMiddleware 记 WARN。
"""

from __future__ import annotations

import logging
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from app.core.config import Settings
from app.core.context import context_log_fields

_CONFIGURED_MARKER = "_yms_agent_handler"
_FORMAT = (
    "%(asctime)s %(levelname)s %(name)s "
    "traceId=%(traceId)s sessionId=%(sessionId)s userId=%(userId)s tenantId=%(tenantId)s "
    "%(message)s"
)
_EXTRA_FIELDS = (
    "method",
    "path",
    "status",
    "durationMs",
    "event",
    "tool",
    "apiName",
    "errorCode",
)

_zone: ZoneInfo | None = None


class RequestContextFilter(logging.Filter):
    """把 contextvar 中的链路字段注入每条日志记录。"""

    def filter(self, record: logging.LogRecord) -> bool:
        for key, value in context_log_fields().items():
            setattr(record, key, value)
        return True


class KeyValueFormatter(logging.Formatter):
    """在标准字段后追加可选的 key=value 字段，空字段不输出。"""

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:  # noqa: N802
        zone = _zone or ZoneInfo("UTC")
        return datetime.fromtimestamp(record.created, zone).isoformat(timespec="milliseconds")

    def format(self, record: logging.LogRecord) -> str:
        base = super().format(record)
        extras = " ".join(
            f"{key}={getattr(record, key)}" for key in _EXTRA_FIELDS if getattr(record, key, None) is not None
        )
        return f"{base} {extras}" if extras else base


def configure_logging(settings: Settings) -> None:
    """幂等配置；重复调用不会叠加 handler（测试与 reload 安全）。"""
    global _zone
    _zone = ZoneInfo(settings.tz)

    level = getattr(logging, settings.app_log_level, logging.INFO)
    root = logging.getLogger()
    root.setLevel(level)

    if not any(getattr(handler, _CONFIGURED_MARKER, False) for handler in root.handlers):
        handler = logging.StreamHandler(sys.stdout)
        setattr(handler, _CONFIGURED_MARKER, True)
        handler.setLevel(level)
        handler.addFilter(RequestContextFilter())
        handler.setFormatter(KeyValueFormatter(_FORMAT))
        root.addHandler(handler)

    # 访问日志由 TraceMiddleware 统一输出（含 traceId 与耗时），禁用 uvicorn 自带访问日志。
    uvicorn_access = logging.getLogger("uvicorn.access")
    uvicorn_access.disabled = True
    uvicorn_access.propagate = False

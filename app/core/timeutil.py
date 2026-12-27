"""时间工具：统一使用配置时区（默认 Asia/Shanghai），对外时间戳带偏移。"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from app.core.config import get_settings


def get_zone(tz_name: str | None = None) -> ZoneInfo:
    return ZoneInfo(tz_name or get_settings().tz)


def now_local(tz_name: str | None = None) -> datetime:
    return datetime.now(get_zone(tz_name))


def now_iso(tz_name: str | None = None) -> str:
    """ISO8601，秒级精度，带偏移，例如 ``2026-12-23T10:00:00+08:00``。"""
    return now_local(tz_name).isoformat(timespec="seconds")

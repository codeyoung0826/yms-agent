"""SSE 编码（SRS 3.3 / O-06）。

契约：只输出 ``event:`` / ``data:`` / 空行；禁止心跳与注释行；
事件名限定为 8 类，避免无意扩展前端契约。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import orjson

from app.core.constants import SSE_EVENT_NAMES, SSE_RESPONSE_HEADERS


def sse_event(event: str, data: Mapping[str, Any]) -> bytes:
    """编码单个 SSE 事件。``data`` 由 orjson 序列化，天然不会产生裸换行。"""
    if event not in SSE_EVENT_NAMES:
        raise ValueError(f"未定义的 SSE 事件：{event!r}")
    payload = orjson.dumps(dict(data))
    return b"event: " + event.encode("ascii") + b"\ndata: " + payload + b"\n\n"


def sse_headers() -> dict[str, str]:
    """每次响应使用独立副本，避免调用方意外修改全局常量。"""
    return dict(SSE_RESPONSE_HEADERS)

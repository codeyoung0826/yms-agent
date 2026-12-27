"""SSE 契约常量（SRS 3.3：8 类事件；禁止心跳/注释行）。

来源：`docs/requirements/FINAL-SRS-YMS-Agent-v1.0.md` 3.3。
编码器见 ``app.core.sse``；本模块只定义对外协议常量，不依赖任何 app 模块。
"""

from __future__ import annotations

from typing import Final

SSE_EVENT_NAMES: Final[frozenset[str]] = frozenset(
    {
        "status",
        "thinking",
        "session",
        "tool_call",
        "tool_done",
        "delta",
        "done",
        "error",
    }
)

SSE_TOOL_RESULT_MAX_CHARS: Final[int] = 500

SSE_RESPONSE_HEADERS: Final[dict[str, str]] = {
    "Content-Type": "text/event-stream; charset=utf-8",
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}

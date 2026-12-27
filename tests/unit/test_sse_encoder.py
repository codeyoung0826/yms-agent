"""SSE 编码单元测试：8 类事件、无注释行、payload 不产生裸换行。"""

from __future__ import annotations

import json

import pytest
from app.core.sse import sse_event


def test_event_is_single_sse_frame():
    encoded = sse_event("delta", {"delta": "你好"})

    assert encoded.startswith(b"event: delta\ndata: ")
    assert encoded.endswith(b"\n\n")
    assert encoded.count(b"\n\n") == 1


def test_payload_with_newline_stays_single_data_line():
    encoded = sse_event("delta", {"delta": "line1\nline2"})
    text = encoded.decode("utf-8")

    assert text.count("\n\n") == 1
    data_line = next(line for line in text.split("\n") if line.startswith("data: "))
    assert json.loads(data_line[len("data: ") :])["delta"] == "line1\nline2"


def test_unknown_event_name_is_rejected():
    with pytest.raises(ValueError):
        sse_event("heartbeat", {"ts": 1})

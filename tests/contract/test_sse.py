"""SSE 契约测试（SRS 3.3 / O-06）：事件名、顺序、payload、无心跳、响应头。

IN-02 起 ``/chat/stream`` 接入真实编排（测试使用 FakeLlm 替身，不访问 DeepSeek）。
"""

from __future__ import annotations

import json

from app.schemas.sse import SSE_EVENT_NAMES


def parse_sse(body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in body.split("\n\n"):
        if not block.strip():
            continue
        lines = block.split("\n")
        event = next(line[len("event: ") :] for line in lines if line.startswith("event: "))
        data = next(line[len("data: ") :] for line in lines if line.startswith("data: "))
        events.append((event, json.loads(data)))
    return events


def test_stream_emits_status_session_delta_done(client):
    with client.stream("POST", "/api/agent/chat/stream", json={"message": "你好"}) as response:
        assert response.status_code == 200
        body = response.read().decode("utf-8")

    events = parse_sse(body)
    names = [name for name, _ in events]
    assert names[0] == "status"
    assert names[1] == "session"
    assert names[-1] == "done"
    assert "delta" in names

    status_payload = events[0][1]
    assert status_payload["stage"] == "prepare"
    assert status_payload["message"]

    session_payload = events[1][1]
    done_payload = events[-1][1]
    assert session_payload["sessionId"] == done_payload["sessionId"]
    assert done_payload["answer"] == "你好，我是 YMS 助手。"
    assert done_payload["appliedMode"] == "TEXT_ONLY"
    assert done_payload["ragHitCount"] == 0
    assert done_payload["ragConfidence"] == 0.0
    assert done_payload["citations"] == []
    assert "toolResults" not in done_payload


def test_stream_uses_custom_session_id(client):
    with client.stream(
        "POST", "/api/agent/chat/stream", json={"message": "hi", "sessionId": "session-1"}
    ) as response:
        body = response.read().decode("utf-8")

    events = parse_sse(body)
    assert events[1][1]["sessionId"] == "session-1"
    assert events[-1][1]["sessionId"] == "session-1"


def test_stream_response_headers(client):
    with client.stream("POST", "/api/agent/chat/stream", json={"message": "hi"}) as response:
        assert response.headers["content-type"] == "text/event-stream; charset=utf-8"
        assert response.headers["cache-control"] == "no-cache"
        assert response.headers["x-accel-buffering"] == "no"
        assert response.headers["x-trace-id"]
        response.read()


def test_stream_contains_no_heartbeat_comments(client):
    with client.stream("POST", "/api/agent/chat/stream", json={"message": "hi"}) as response:
        body = response.read().decode("utf-8")

    for line in body.split("\n"):
        assert not line.startswith(":"), f"禁止心跳/注释行：{line!r}"

    events = parse_sse(body)
    assert {name for name, _ in events} <= SSE_EVENT_NAMES

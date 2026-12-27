"""统一错误响应契约（SRS 3.4 / FR-CHAT-006）。"""

from __future__ import annotations

import re
import uuid

TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+08:00$")


def assert_error(response, status: int, code: str) -> dict:
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"code", "message", "path", "traceId", "timestamp"}
    assert body["code"] == code
    assert body["message"]
    assert body["path"] == response.request.url.path
    assert body["traceId"]
    assert TIMESTAMP_RE.match(body["timestamp"]), body["timestamp"]
    assert response.headers["x-trace-id"] == body["traceId"]
    return body


def test_unknown_path_returns_404(client):
    assert_error(client.get("/api/agent/not-exists"), 404, "NOT_FOUND")


def test_wrong_method_returns_405_with_allow_header(client):
    response = client.get("/api/agent/chat/stream")

    assert_error(response, 405, "METHOD_NOT_ALLOWED")
    assert response.headers.get("allow") == "POST"


def test_non_json_content_type_returns_415(client):
    response = client.post(
        "/api/agent/chat/stream",
        content=b'{"message": "hi"}',
        headers={"Content-Type": "text/plain"},
    )

    assert_error(response, 415, "UNSUPPORTED_MEDIA_TYPE")


def test_invalid_json_returns_400_invalid_request_body(client):
    response = client.post(
        "/api/agent/chat/stream",
        content=b"{not-json",
        headers={"Content-Type": "application/json"},
    )

    assert_error(response, 400, "INVALID_REQUEST_BODY")


def test_invalid_utf8_body_returns_400_invalid_request_body(client):
    response = client.post(
        "/api/agent/chat/stream",
        content=b'{"message": "\xff"}',
        headers={"Content-Type": "application/json"},
    )

    assert_error(response, 400, "INVALID_REQUEST_BODY")


def test_empty_message_returns_400(client):
    assert_error(client.post("/api/agent/chat/stream", json={"message": ""}), 400, "VALIDATION_ERROR")


def test_blank_message_returns_400_with_readable_message(client):
    body = assert_error(
        client.post("/api/agent/chat/stream", json={"message": "   \n\t "}),
        400,
        "VALIDATION_ERROR",
    )
    assert "message cannot be blank" in body["message"]


def test_message_longer_than_limit_returns_400(client):
    assert_error(
        client.post("/api/agent/chat/stream", json={"message": "a" * 4001}),
        400,
        "VALIDATION_ERROR",
    )


def test_session_id_longer_than_limit_returns_400(client):
    assert_error(
        client.post("/api/agent/chat/stream", json={"message": "hi", "sessionId": "s" * 65}),
        400,
        "VALIDATION_ERROR",
    )


def test_message_at_upper_bound_is_accepted(client):
    response = client.post("/api/agent/chat/stream", json={"message": "a" * 4000})

    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]


def test_trace_id_is_echoed_when_provided(client):
    response = client.get("/health", headers={"X-Trace-Id": "trace-abc-123"})

    assert response.headers["x-trace-id"] == "trace-abc-123"


def test_trace_id_is_generated_when_missing(client):
    response = client.get("/health")

    generated = response.headers["x-trace-id"]
    assert str(uuid.UUID(generated)) == generated


def test_trace_id_header_is_sanitized(client):
    response = client.get("/health", headers={"X-Trace-Id": "evil\r\nInjected: 1"})

    trace_id = response.headers["x-trace-id"]
    assert "\r" not in trace_id and "\n" not in trace_id and " " not in trace_id


def test_access_log_carries_trace_and_http_fields(client, caplog):
    import logging

    with caplog.at_level(logging.INFO, logger="yms_agent.access"):
        client.get("/health", headers={"X-Trace-Id": "trace-log-1"})

    records = [record for record in caplog.records if record.name == "yms_agent.access"]
    assert records, "未产生访问日志"
    record = records[-1]
    assert record.traceId == "trace-log-1"
    assert record.method == "GET"
    assert record.path == "/health"
    assert record.status == 200
    assert record.durationMs >= 0

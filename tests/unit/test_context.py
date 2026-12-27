"""上下文与日志 filter 单元测试（FR-CHAT-007 / FR-OPS-002）。"""

from __future__ import annotations

import logging
import uuid

from app.core.context import (
    RequestContext,
    bind_request_context,
    build_request_context,
    get_request_context,
    reset_request_context,
)
from app.core.logging import RequestContextFilter


def make_scope(headers: list[tuple[bytes, bytes]]) -> dict:
    return {"type": "http", "method": "GET", "path": "/health", "headers": headers}


def test_trace_id_alias_precedence():
    ctx = build_request_context(
        make_scope(
            [
                (b"x-b3-traceid", b"b3-trace"),
                (b"traceid", b"plain-trace"),
                (b"x-trace-id", b"primary-trace"),
            ]
        )
    )

    assert ctx.trace_id == "primary-trace"


def test_trace_id_generated_when_missing():
    ctx = build_request_context(make_scope([]))

    assert str(uuid.UUID(ctx.trace_id)) == ctx.trace_id


def test_context_values_are_sanitized():
    ctx = build_request_context(
        make_scope([(b"x-trace-id", b"evil\r\nInjected: 1"), (b"x-session-id", b"")])
    )

    assert "\r" not in ctx.trace_id and "\n" not in ctx.trace_id
    assert ctx.session_id is None


def test_context_headers_are_parsed():
    ctx = build_request_context(
        make_scope(
            [
                (b"x-session-id", b"s-1"),
                (b"x-user-id", b"u-1"),
                (b"x-tenant-id", b"t-1"),
                (b"authorization", b"Bearer xyz"),
            ]
        )
    )

    assert (ctx.session_id, ctx.user_id, ctx.tenant_id) == ("s-1", "u-1", "t-1")
    assert ctx.authorization == "Bearer xyz"
    assert "xyz" not in repr(ctx)  # Authorization 不得出现在 repr/日志


def test_filter_injects_context_fields():
    token = bind_request_context(RequestContext(trace_id="t-1", user_id="u-1"))
    try:
        record = logging.LogRecord("test", logging.INFO, __file__, 1, "hello", (), None)
        assert RequestContextFilter().filter(record) is True
        assert (record.traceId, record.sessionId, record.userId) == ("t-1", "-", "u-1")
    finally:
        reset_request_context(token)


def test_filter_falls_back_to_dash_without_context():
    record = logging.LogRecord("test", logging.INFO, __file__, 1, "hello", (), None)
    RequestContextFilter().filter(record)

    assert (record.traceId, record.sessionId, record.userId, record.tenantId) == ("-", "-", "-", "-")


def test_context_is_cleared_after_reset():
    token = bind_request_context(RequestContext(trace_id="t-1"))
    reset_request_context(token)

    assert get_request_context() is None

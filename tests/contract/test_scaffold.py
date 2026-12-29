"""占位端点契约：未实现的端点返回 501 NOT_IMPLEMENTED，且错误结构统一。"""

from __future__ import annotations

STREAM_ENDPOINT = ("POST", "/api/agent/chat/stream")
DETAIL_ENDPOINT = ("POST", "/api/agent/chat/detail")


def test_placeholder_endpoints_return_501(client, contract_endpoints):
    # IN-02 起 chat/stream 与 chat/detail 已实现，其余 14 个仍为占位
    placeholders = sorted(contract_endpoints - {STREAM_ENDPOINT, DETAIL_ENDPOINT})
    assert len(placeholders) == 14

    for method, path in placeholders:
        kwargs = {"json": {"message": "ping"}} if method == "POST" else {}
        response = client.request(method, path, **kwargs)

        assert response.status_code == 501, f"{method} {path}: {response.text}"
        body = response.json()
        assert body["code"] == "NOT_IMPLEMENTED"
        assert body["path"] == path
        assert "IN-" in body["message"]
        assert response.headers["x-trace-id"] == body["traceId"]

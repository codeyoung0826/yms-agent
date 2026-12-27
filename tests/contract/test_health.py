"""健康检查契约（FR-OPS-001）。"""

from __future__ import annotations


def test_actuator_health_returns_up_with_components(client):
    response = client.get("/actuator/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "UP"
    assert set(body["components"]) == {"db", "redis", "minio", "llm", "rag"}
    # IN-01 尚未接入依赖客户端，组件应为 UNKNOWN 而不是伪造 UP
    assert {item["status"] for item in body["components"].values()} == {"UNKNOWN"}
    assert response.headers["x-trace-id"]


def test_simple_health_is_liveness(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "UP"}

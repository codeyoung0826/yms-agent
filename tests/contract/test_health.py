"""健康检查契约（FR-OPS-001）。"""

from __future__ import annotations


def test_actuator_health_reports_redis_and_unknown_others(client):
    response = client.get("/actuator/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "UP"
    assert set(body["components"]) == {"db", "redis", "minio", "llm", "rag"}
    # IN-02 仅接入 Redis 健康检查；其余组件尚未接入，保持 UNKNOWN 而不是伪造 UP
    assert body["components"]["redis"]["status"] == "UP"
    assert {
        name: item["status"]
        for name, item in body["components"].items()
        if name != "redis"
    } == {"db": "UNKNOWN", "minio": "UNKNOWN", "llm": "UNKNOWN", "rag": "UNKNOWN"}
    assert response.headers["x-trace-id"]


def test_actuator_health_returns_503_when_redis_down(client):
    from tests.fakes import FakeRedisStore, make_test_client

    down_redis = FakeRedisStore(ping_result=False)
    try:
        with make_test_client(redis=down_redis) as (down_client, _llm, _services):
            response = down_client.get("/actuator/health")

        assert response.status_code == 503
        assert response.json()["status"] == "DOWN"
        assert response.json()["components"]["redis"]["status"] == "DOWN"
    finally:
        # 恢复会话级夹具注册的 UP 检查器，避免影响后续用例
        client.app.state.services.register_health_checks()


def test_simple_health_is_liveness(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "UP"}

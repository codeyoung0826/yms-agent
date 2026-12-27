"""路由表契约：16 个业务端点 + 健康检查全部注册，方法/路径与 SRS 3.1 一致。

FastAPI 0.168 起，``include_router`` 采用惰性包含（``_IncludedRouter``），
``app.routes`` 不再展开子路由；因此以 OpenAPI schema 作为已挂载路由的事实来源。
"""

from __future__ import annotations


def _schema_endpoints(app) -> set[tuple[str, str]]:
    schema = app.openapi()
    return {
        (method.upper(), path)
        for path, operations in schema["paths"].items()
        for method in operations
    }


def test_all_16_contract_endpoints_registered(client, contract_endpoints):
    actual = {
        (method, path)
        for method, path in _schema_endpoints(client.app)
        if path.startswith("/api/agent")
    }

    assert actual == set(contract_endpoints)
    assert len(actual) == 16


def test_health_endpoints_registered(client):
    paths = {path for _, path in _schema_endpoints(client.app)}

    assert {"/actuator/health", "/health"} <= paths

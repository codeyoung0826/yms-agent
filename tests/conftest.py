"""契约/集成测试公共夹具。"""

from __future__ import annotations

import pytest
from app.core.config import get_settings
from app.main import create_app
from fastapi.testclient import TestClient
from tests.fakes import build_test_services

# SRS 3.1：16 个业务端点（健康检查不计入）
CONTRACT_ENDPOINTS: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", "/api/agent/chat/stream"),
        ("POST", "/api/agent/chat/detail"),
        ("POST", "/api/agent/rag/reindex"),
        ("GET", "/api/agent/rag/stats"),
        ("GET", "/api/agent/rag/retrieve"),
        ("POST", "/api/agent/apis/reload"),
        ("GET", "/api/agent/apis/stats"),
        ("POST", "/api/agent/terms/reload"),
        ("GET", "/api/agent/terms/stats"),
        ("POST", "/api/agent/terms/rules/reload"),
        ("GET", "/api/agent/terms/rules/stats"),
        ("POST", "/api/agent/terms/upsert"),
        ("GET", "/api/agent/terms/enrich"),
        ("POST", "/api/agent/terms/learn"),
        ("POST", "/api/agent/terms/batch-upsert"),
        ("GET", "/api/agent/files/local"),
    }
)


@pytest.fixture(scope="session")
def client() -> TestClient:
    get_settings.cache_clear()
    services = build_test_services()
    app = create_app(services=services)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def contract_endpoints() -> frozenset[tuple[str, str]]:
    return CONTRACT_ENDPOINTS

"""配置层单元测试：不变量校验、密钥脱敏、必填检查。"""

from __future__ import annotations

import json

import pytest
from app.core.config import Settings
from pydantic import ValidationError


def make_settings(monkeypatch: pytest.MonkeyPatch, **env: str) -> Settings:
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


def test_defaults_are_loopback_single_worker():
    settings = Settings(_env_file=None)

    assert settings.app_host == "127.0.0.1"
    assert settings.app_port == 18080
    assert settings.app_workers == 1
    assert settings.embedding_dim == 512
    assert settings.docs_enabled is True


def test_workers_must_be_one(monkeypatch):
    with pytest.raises(ValidationError, match="APP_WORKERS"):
        make_settings(monkeypatch, APP_WORKERS="2")


def test_host_must_be_loopback(monkeypatch):
    with pytest.raises(ValidationError, match="APP_HOST"):
        make_settings(monkeypatch, APP_HOST="0.0.0.0")


def test_embedding_dim_must_be_512(monkeypatch):
    with pytest.raises(ValidationError, match="EMBEDDING_DIM"):
        make_settings(monkeypatch, EMBEDDING_DIM="256")


def test_invalid_log_level_is_rejected(monkeypatch):
    with pytest.raises(ValidationError, match="APP_LOG_LEVEL"):
        make_settings(monkeypatch, APP_LOG_LEVEL="LOUD")


def test_prod_disables_docs_and_forces_info_level(monkeypatch):
    settings = make_settings(monkeypatch, APP_ENV="prod", APP_LOG_LEVEL="DEBUG")

    assert settings.docs_enabled is False
    assert settings.app_log_level == "INFO"


def test_invalid_app_env_is_rejected(monkeypatch):
    with pytest.raises(ValidationError):
        make_settings(monkeypatch, APP_ENV="staging")


def test_safe_summary_never_contains_secrets(monkeypatch):
    settings = make_settings(
        monkeypatch,
        DEEPSEEK_API_KEY="sk-should-not-appear",
        POSTGRES_DSN="postgresql://user:db-password@db.internal:5432/yms",
        REDIS_URL="redis://:redis-password@redis.internal:6379/0",
        MINIO_SECRET_KEY="minio-secret",
    )

    summary = json.dumps(settings.safe_summary(), ensure_ascii=False)

    for secret in ("sk-should-not-appear", "db-password", "redis-password", "minio-secret"):
        assert secret not in summary


def test_require_runtime_credentials_lists_missing():
    settings = Settings(_env_file=None)

    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY"):
        settings.require_runtime_credentials()


def test_require_runtime_credentials_passes_when_configured(monkeypatch):
    settings = make_settings(
        monkeypatch,
        DEEPSEEK_BASE_URL="https://llm.example/v1",
        DEEPSEEK_API_KEY="sk-test",
        YMS_BASE_URL="http://127.0.0.1:8080",
        POSTGRES_DSN="postgresql://u:p@127.0.0.1:5432/db",
        REDIS_URL="redis://127.0.0.1:6379/0",
        MINIO_ENDPOINT="http://127.0.0.1:9000",
        MINIO_ACCESS_KEY="key",
        MINIO_SECRET_KEY="secret",
    )

    settings.require_runtime_credentials()  # 不抛异常即通过


def test_secrets_are_wrapped(monkeypatch):
    settings = make_settings(monkeypatch, DEEPSEEK_API_KEY="sk-test")

    assert settings.deepseek_api_key is not None
    assert settings.deepseek_api_key.get_secret_value() == "sk-test"
    assert "sk-test" not in repr(settings.deepseek_api_key)


def test_config_error_does_not_leak_secrets(monkeypatch):
    from app.core.config import ConfigurationError, get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("APP_WORKERS", "2")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-must-not-leak")
    try:
        with pytest.raises(ConfigurationError) as info:
            get_settings()
        message = str(info.value)
        assert "APP_WORKERS" in message
        assert "sk-must-not-leak" not in message
    finally:
        get_settings.cache_clear()

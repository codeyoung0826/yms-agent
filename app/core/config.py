"""应用配置（pydantic-settings）。

分层约定（技术方案 2.5）：
- 默认值：``app/core/constants.py``（业务调参，固定）。
- 环境配置：``.env`` / systemd ``EnvironmentFile``（地址、凭证、路径、开关）。
- 本模块只承载环境配置，且所有密钥使用 ``SecretStr``，禁止在日志/响应中打印。

IN-01 不连接任何外部依赖，因此 DSN/密钥等允许为空；后续迭代启动时
通过 ``require_runtime_credentials()`` 显式校验依赖是否就绪。
"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]

# 当前迭代实际使用的运行依赖组（IN-02：DeepSeek + Redis）；后续迭代逐步扩展。
ACTIVE_DEPENDENCY_GROUPS: tuple[str, ...] = ("deepseek", "redis")

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


class ConfigurationError(RuntimeError):
    """配置校验失败；消息只含字段与原因，绝不包含原始输入值（可能含密钥）。"""


class Settings(BaseSettings):
    """全部环境变量配置。字段名大小写不敏感，对应同名大写环境变量。"""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ===== 运行 =====
    app_env: Literal["dev", "test", "prod"] = "dev"
    app_host: str = "127.0.0.1"
    app_port: int = Field(default=18080, ge=1, le=65535)
    app_workers: int = 1
    app_log_level: str = "INFO"
    tz: str = "Asia/Shanghai"

    # ===== 路径 =====
    app_prompt_dir: Path = PROJECT_ROOT / "assets" / "prompts"
    app_api_catalog_dir: Path = PROJECT_ROOT / "apis"
    app_term_dir: Path = PROJECT_ROOT / "terms"
    app_dashboard_template_dir: Path = PROJECT_ROOT / "templates" / "dashboard"
    app_export_fallback_dir: Path = PROJECT_ROOT / "_artifacts" / "exports"
    app_model_path: Path = PROJECT_ROOT / "assets" / "models" / "bge-small-zh-v1.5"

    # ===== DeepSeek =====
    deepseek_base_url: str | None = None
    deepseek_api_key: SecretStr | None = None
    deepseek_model: str = "deepseek-chat"
    deepseek_temperature: float = 0.0
    deepseek_max_tokens: int = 1024
    deepseek_timeout_seconds: float = 60.0
    deepseek_max_retries: int = 2

    # ===== 下游 YMS =====
    yms_base_url: str | None = None
    yms_connect_timeout_seconds: float = 3.0
    yms_read_timeout_seconds: float = 10.0
    yms_max_connections: int = 200
    yms_max_keepalive: int = 100
    yms_bulkhead_max_concurrent: int = 120
    yms_retry_max_attempts: int = 2
    yms_circuit_failure_rate: int = Field(default=50, ge=0, le=100)
    yms_circuit_open_seconds: float = 10.0

    # ===== PostgreSQL =====
    postgres_dsn: SecretStr | None = None
    postgres_pool_min: int = 2
    postgres_pool_max: int = 10

    # ===== Redis =====
    redis_url: SecretStr | None = None
    redis_chat_memory_ttl_seconds: int = 604_800
    redis_term_cache_ttl_seconds: int = 43_200

    # ===== MinIO =====
    minio_endpoint: str | None = None
    minio_public_endpoint: str | None = None
    minio_access_key: SecretStr | None = None
    minio_secret_key: SecretStr | None = None
    minio_bucket_knowledge: str = "knowledge"
    minio_bucket_export: str = "agent-export"
    minio_secure: bool = False
    minio_region: str = "us-east-1"
    minio_presign_expires_seconds: int = 86_400

    # ===== 模型与解析 =====
    embedding_device: str = "cpu"
    embedding_batch_size: int = 64
    embedding_dim: int = 512
    hf_hub_offline: bool = True
    transformers_offline: bool = True
    ocr_enabled: bool = False

    # ===== RAG =====
    rag_sync_on_startup: bool = True
    rag_clear_on_empty_source: bool = False
    rag_max_objects: int = 10_000

    # ===== 数据集 =====
    dataset_spool_threshold: int = Field(default=200_000, ge=0)

    # ===== 代理（可选）=====
    https_proxy: str | None = None
    no_proxy: str | None = None

    @model_validator(mode="after")
    def _validate_invariants(self) -> Settings:
        if self.app_workers != 1:
            raise ValueError("APP_WORKERS 必须为 1：进程内状态是设计前提，多 worker 会串台")
        if self.app_host not in _LOOPBACK_HOSTS:
            raise ValueError(f"APP_HOST 必须是回环地址 {sorted(_LOOPBACK_HOSTS)}，应用不得对外监听")
        if self.embedding_dim != 512:
            raise ValueError("EMBEDDING_DIM 必须为 512，与 pgvector vector(512) 列一致")
        if self.app_log_level.upper() not in _LOG_LEVELS:
            raise ValueError(f"APP_LOG_LEVEL 非法：{self.app_log_level!r}")
        self.app_log_level = self.app_log_level.upper()
        if self.app_env == "prod" and logging.getLevelName(self.app_log_level) < logging.INFO:
            # 生产环境日志级别不低于 INFO（技术方案 2.5）
            self.app_log_level = "INFO"
        if self.postgres_pool_min > self.postgres_pool_max:
            raise ValueError("POSTGRES_POOL_MIN 不得大于 POSTGRES_POOL_MAX")
        return self

    @property
    def is_prod(self) -> bool:
        return self.app_env == "prod"

    @property
    def docs_enabled(self) -> bool:
        """调试文档页仅非生产环境开放。"""
        return not self.is_prod

    def safe_summary(self) -> dict[str, Any]:
        """启动日志用的非敏感摘要：绝不包含密钥、DSN、授权信息。"""
        return {
            "appEnv": self.app_env,
            "host": self.app_host,
            "port": self.app_port,
            "workers": self.app_workers,
            "logLevel": self.app_log_level,
            "tz": self.tz,
            "promptDir": str(self.app_prompt_dir),
            "apiCatalogDir": str(self.app_api_catalog_dir),
            "termDir": str(self.app_term_dir),
            "dashboardTemplateDir": str(self.app_dashboard_template_dir),
            "exportFallbackDir": str(self.app_export_fallback_dir),
            "modelPath": str(self.app_model_path),
            "ragSyncOnStartup": self.rag_sync_on_startup,
            "ocrEnabled": self.ocr_enabled,
            "datasetSpoolThreshold": self.dataset_spool_threshold,
        }

    def require_runtime_credentials(self, *, required: tuple[str, ...] | None = None) -> None:
        """在真正使用依赖前调用，缺失即启动失败。

        - ``required=None``：校验全部运行依赖（IN-03+ 完整模式）。
        - IN-02 仅使用 DeepSeek 与 Redis，可传 ``("deepseek", "redis")``。
        - 返回值只含环境变量名，绝不输出具体值。
        """
        groups: dict[str, tuple[list[str], list[str]]] = {
            "deepseek": (
                ["DEEPSEEK_API_KEY/DEEPSEEK_BASE_URL"],
                [] if self.deepseek_api_key and self.deepseek_base_url else ["DEEPSEEK_API_KEY/DEEPSEEK_BASE_URL"],
            ),
            "yms": (["YMS_BASE_URL"], [] if self.yms_base_url else ["YMS_BASE_URL"]),
            "postgres": (["POSTGRES_DSN"], [] if self.postgres_dsn else ["POSTGRES_DSN"]),
            "redis": (["REDIS_URL"], [] if self.redis_url else ["REDIS_URL"]),
            "minio": (
                ["MINIO_ENDPOINT/MINIO_ACCESS_KEY/MINIO_SECRET_KEY"],
                []
                if self.minio_endpoint and self.minio_access_key and self.minio_secret_key
                else ["MINIO_ENDPOINT/MINIO_ACCESS_KEY/MINIO_SECRET_KEY"],
            ),
        }
        selected = tuple(groups) if required is None else tuple(required)
        unknown = [name for name in selected if name not in groups]
        if unknown:
            raise ValueError(f"未定义的依赖组：{', '.join(unknown)}")
        missing: list[str] = []
        for name in selected:
            missing.extend(groups[name][1])
        if missing:
            raise ValueError("缺少运行所需配置：" + ", ".join(missing))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程内单例配置；测试可调用 ``get_settings.cache_clear()`` 重载。

    校验失败时抛 ``ConfigurationError``，只保留字段名与原因；
    Pydantic 默认错误信息会附带整个输入字典（可能含密钥），这里显式丢弃。
    """
    try:
        return Settings()
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(part) for part in error.get('loc', ())) or 'config'}: {error.get('msg', '')}"
            for error in exc.errors(include_url=False)
        )
        raise ConfigurationError(f"配置校验失败：{details}") from None


def apply_process_env(settings: Settings) -> None:
    """把需要透传给第三方库的开关写入进程环境变量。

    pydantic-settings 只读取 ``.env``，不会导出到 ``os.environ``；
    huggingface/transformers 直接读进程环境，因此这里显式同步。
    """
    import os

    os.environ["HF_HUB_OFFLINE"] = "1" if settings.hf_hub_offline else "0"
    os.environ["TRANSFORMERS_OFFLINE"] = "1" if settings.transformers_offline else "0"

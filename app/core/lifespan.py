"""应用生命周期（技术方案 2.4）。

启动顺序：
1. 日志与配置；运行依赖校验失败 → 启动失败（不进入半可用状态）。
2. 加载 Prompt / API 目录契约资产；缺失 → 启动失败。
3. 构建 DeepSeek 客户端、工具注册表、Redis 记忆；Redis 不可用仅 WARN，能力降级。
4. 注册健康检查器（IN-02：redis、llm；db/minio/rag 待后续迭代）。

关闭时关闭 LLM / Redis 客户端。
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import __version__
from app.chat.services import AppServices, build_services
from app.core.config import ACTIVE_DEPENDENCY_GROUPS, Settings, apply_process_env
from app.core.logging import configure_logging

_logger = logging.getLogger("yms_agent.lifespan")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    configure_logging(settings)
    apply_process_env(settings)

    _logger.info(
        "yms-agent starting version=%s env=%s host=%s port=%s workers=%s",
        __version__,
        settings.app_env,
        settings.app_host,
        settings.app_port,
        settings.app_workers,
        extra={"event": "startup"},
    )

    services: AppServices | None = getattr(app.state, "services", None)
    owns_services = services is None
    if owns_services:
        settings.require_runtime_credentials(required=ACTIVE_DEPENDENCY_GROUPS)
        services = build_services(settings)
        app.state.services = services
    services.register_health_checks()
    if not await services.redis.ping():
        _logger.warning("Redis 不可用，对话记忆降级为空", extra={"event": "redis_unavailable"})
    _logger.info("对话编排已接入（IN-02：DeepSeek 流式 + listAvailableApis 工具循环）")

    try:
        yield
    finally:
        if owns_services:
            await services.close()
            app.state.services = None
        _logger.info("yms-agent stopped", extra={"event": "shutdown"})


__all__ = ["lifespan"]

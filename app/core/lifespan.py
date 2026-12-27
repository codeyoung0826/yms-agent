"""应用生命周期（技术方案 2.4）。

IN-01 只做日志与配置初始化；DB/Redis/MinIO/Prompt 资产加载按迭代接入：
- IN-02：LLM、Redis 记忆；
- IN-03：API 目录、术语；
- IN-04：RAG/DB；
- IN-06：看板模板。
缺失契约资产目录时仅 WARN（骨架期目录可能为空），对应迭代改为启动失败。
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import __version__
from app.core.config import Settings, apply_process_env
from app.core.logging import configure_logging

_logger = logging.getLogger("yms_agent.lifespan")

_ASSET_DIR_FIELDS = (
    "app_prompt_dir",
    "app_api_catalog_dir",
    "app_term_dir",
    "app_dashboard_template_dir",
)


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
    for field_name in _ASSET_DIR_FIELDS:
        path = getattr(settings, field_name)
        if not path.exists():
            _logger.warning("契约资产目录缺失：%s=%s（将由后续迭代补齐）", field_name, path)
    _logger.info("对话编排未接入（IN-01 骨架模式：status/session/done）")

    try:
        yield
    finally:
        _logger.info("yms-agent stopped", extra={"event": "shutdown"})

"""FastAPI 应用组装。

启动方式：
    python -m app            # 使用配置中的 APP_HOST/APP_PORT（回环）
    python -m uvicorn app.main:app --host 127.0.0.1 --port 18080 --workers 1
"""

from __future__ import annotations

from fastapi import FastAPI

from app import __version__
from app.api.errors import register_exception_handlers
from app.api.middleware import JsonContentTypeMiddleware
from app.api.routers import build_router
from app.chat.services import AppServices
from app.core.config import Settings, get_settings
from app.core.lifespan import lifespan
from app.observability.trace import TraceMiddleware


def create_app(settings: Settings | None = None, services: AppServices | None = None) -> FastAPI:
    settings = settings or get_settings()

    app = FastAPI(
        title="yms-agent",
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )
    app.state.settings = settings
    if services is not None:
        app.state.services = services

    # 注意顺序：后添加的中间件在最外层；Trace 必须最外层，保证错误响应也带 traceId。
    app.add_middleware(JsonContentTypeMiddleware)
    app.add_middleware(TraceMiddleware)

    register_exception_handlers(app)
    app.include_router(build_router())
    return app


app = create_app()

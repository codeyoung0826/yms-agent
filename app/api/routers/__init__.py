"""路由聚合：16 个业务端点 + 健康检查。"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routers import apis, chat, files, health, rag, terms

API_PREFIX = "/api/agent"


def build_router() -> APIRouter:
    root = APIRouter()
    root.include_router(health.router)

    api = APIRouter(prefix=API_PREFIX)
    api.include_router(chat.router)
    api.include_router(rag.router)
    api.include_router(apis.router)
    api.include_router(terms.router)
    api.include_router(files.router)
    root.include_router(api)
    return root

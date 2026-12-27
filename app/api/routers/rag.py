"""RAG 管理路由（IN-04 实现）。"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.scaffold import not_implemented

router = APIRouter(prefix="/rag", tags=["rag"])


@router.post("/reindex", summary="重建索引")
async def reindex() -> None:
    not_implemented("IN-04")


@router.get("/stats", summary="分段统计")
async def stats() -> None:
    not_implemented("IN-04")


@router.get("/retrieve", summary="调试检索")
async def retrieve() -> None:
    not_implemented("IN-04")

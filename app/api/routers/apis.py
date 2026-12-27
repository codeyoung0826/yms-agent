"""API 目录管理路由（IN-03 实现）。"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.scaffold import not_implemented

router = APIRouter(prefix="/apis", tags=["apis"])


@router.post("/reload", summary="重载 API 目录")
async def reload() -> None:
    not_implemented("IN-03")


@router.get("/stats", summary="API 统计")
async def stats() -> None:
    not_implemented("IN-03")

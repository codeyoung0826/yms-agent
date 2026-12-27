"""本地文件下载路由（IN-07 实现，路径穿越校验）。"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.scaffold import not_implemented

router = APIRouter(prefix="/files", tags=["files"])


@router.get("/local", summary="本地文件下载")
async def local() -> None:
    not_implemented("IN-07")

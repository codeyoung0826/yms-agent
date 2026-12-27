"""术语库管理路由（IN-03 基础能力，IN-07 手工维护）。"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.scaffold import not_implemented

router = APIRouter(prefix="/terms", tags=["terms"])


@router.post("/reload", summary="重载术语+规则")
async def reload() -> None:
    not_implemented("IN-03")


@router.get("/stats", summary="术语统计")
async def stats() -> None:
    not_implemented("IN-03")


@router.post("/rules/reload", summary="重载规则")
async def reload_rules() -> None:
    not_implemented("IN-03")


@router.get("/rules/stats", summary="规则统计")
async def rule_stats() -> None:
    not_implemented("IN-03")


@router.post("/upsert", summary="新增/更新术语")
async def upsert() -> None:
    not_implemented("IN-07")


@router.get("/enrich", summary="术语归一调试")
async def enrich() -> None:
    not_implemented("IN-03")


@router.post("/learn", summary="对话学习")
async def learn() -> None:
    not_implemented("IN-07")


@router.post("/batch-upsert", summary="批量术语")
async def batch_upsert() -> None:
    not_implemented("IN-07")

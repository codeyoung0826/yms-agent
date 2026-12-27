"""健康检查路由。

- ``/health`` 作为 liveness：进程存活即 200。
- ``/actuator/health`` 作为 readiness：返回组件状态；存在 DOWN 时 503。
（技术方案 3.1 的 16 个业务端点之外，健康检查单独计数。）
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response

from app.observability.health import health_service

router = APIRouter(tags=["ops"])


@router.get("/health", summary="liveness 探针")
async def health() -> dict[str, str]:
    return {"status": "UP"}


@router.get("/actuator/health", summary="readiness 探针（组件状态）")
async def actuator_health(response: Response) -> dict[str, Any]:
    snapshot = await health_service.snapshot()
    if snapshot["status"] != "UP":
        response.status_code = 503
    return snapshot

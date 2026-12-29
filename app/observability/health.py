"""健康检查服务（FR-OPS-001 / BR-OPS-001）。

- 结果缓存 5 秒，避免探针打爆依赖。
- IN-02 已注册 ``redis`` 真实检查器（PING）；未注册的组件保持 ``UNKNOWN``，不伪造 ``UP``。
- 后续迭代通过 ``health_service.register`` 注入 db/minio/rag 检查器。
- 不返回密钥、连接串等敏感信息。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

from app.core.constants import HEALTH_CACHE_TTL_SECONDS, HEALTH_CHECK_TIMEOUT_SECONDS

HealthCheck = Callable[[], Awaitable[bool]]
COMPONENT_NAMES: tuple[str, ...] = ("db", "redis", "minio", "llm", "rag")


class HealthService:
    def __init__(self) -> None:
        self._checks: dict[str, HealthCheck] = {}
        self._lock = asyncio.Lock()
        self._cached_at = 0.0
        self._cache: dict[str, Any] | None = None

    def register(self, name: str, check: HealthCheck) -> None:
        if name not in COMPONENT_NAMES:
            raise ValueError(f"未定义的健康组件：{name!r}")
        self._checks[name] = check
        self._cache = None

    def reset(self) -> None:
        """清空已注册检查器与缓存（测试与重新装配时使用）。"""
        self._checks = {}
        self._cache = None
        self._cached_at = 0.0

    async def snapshot(self) -> dict[str, Any]:
        async with self._lock:
            now = time.monotonic()
            if self._cache is not None and now - self._cached_at < HEALTH_CACHE_TTL_SECONDS:
                return _copy_snapshot(self._cache)

            components = {name: {"status": await self._run(name)} for name in COMPONENT_NAMES}
            overall = "DOWN" if any(item["status"] == "DOWN" for item in components.values()) else "UP"
            self._cache = {"status": overall, "components": components}
            self._cached_at = time.monotonic()
            return _copy_snapshot(self._cache)

    async def _run(self, name: str) -> str:
        check = self._checks.get(name)
        if check is None:
            return "UNKNOWN"
        try:
            healthy = await asyncio.wait_for(check(), HEALTH_CHECK_TIMEOUT_SECONDS)
        except Exception:  # noqa: BLE001 - 单项检查失败即 DOWN，不外抛
            return "DOWN"
        return "UP" if healthy else "DOWN"


def _copy_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": snapshot["status"],
        "components": {name: dict(value) for name, value in snapshot["components"].items()},
    }


health_service = HealthService()

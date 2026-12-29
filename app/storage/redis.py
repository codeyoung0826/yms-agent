"""Redis 连接与会话记忆仓储（技术方案 13.2 / FR-CHAT-004 / BR-CHAT-003）。

- 对话记忆 Key：``agent:chat:memory:<sessionId>``，值 JSON，TTL 7 天（保留契约）。
- 每轮对话开始/结束都会清空本轮记忆；多轮上下文由显式 Store 承担，不依赖模型记忆。
- Redis 不可用时记录 WARN 并降级为无记忆，不阻塞对话（技术方案 14.3）。
- 现有开发环境 Redis 为 5.0.14 且经代理，不支持 RESP3：统一使用 ``protocol=2``。
"""

from __future__ import annotations

import contextlib
import logging
from typing import Any

import orjson
from redis.asyncio import Redis

from app.core.config import Settings

_logger = logging.getLogger("yms_agent.storage.redis")

CHAT_MEMORY_KEY_PREFIX = "agent:chat:memory:"


def chat_memory_key(session_id: str) -> str:
    return f"{CHAT_MEMORY_KEY_PREFIX}{session_id}"


class RedisStore:
    """最小 Redis 封装：PING + 会话记忆读/写/删（其余 Key 由后续迭代扩展）。"""

    def __init__(self, client: Redis, memory_ttl_seconds: int) -> None:
        self._client = client
        self._memory_ttl_seconds = memory_ttl_seconds

    @property
    def client(self) -> Redis:
        return self._client

    async def ping(self) -> bool:
        try:
            return bool(await self._client.ping())
        except Exception:  # noqa: BLE001 - 健康检查不允许抛异常
            return False

    async def get_chat_memory(self, session_id: str) -> list[dict[str, Any]]:
        try:
            raw = await self._client.get(chat_memory_key(session_id))
        except Exception as exc:  # noqa: BLE001 - Redis 不可用降级
            _logger.warning("读取对话记忆失败，降级为空：%s", type(exc).__name__)
            return []
        if not raw:
            return []
        try:
            parsed = orjson.loads(raw)
        except orjson.JSONDecodeError:
            return []
        return parsed if isinstance(parsed, list) else []

    async def save_chat_memory(self, session_id: str, messages: list[dict[str, Any]]) -> None:
        try:
            await self._client.set(
                chat_memory_key(session_id),
                orjson.dumps(messages),
                ex=self._memory_ttl_seconds,
            )
        except Exception as exc:  # noqa: BLE001 - Redis 不可用降级
            _logger.warning("写入对话记忆失败，已跳过：%s", type(exc).__name__)

    async def clear_chat_memory(self, session_id: str) -> None:
        try:
            await self._client.delete(chat_memory_key(session_id))
        except Exception as exc:  # noqa: BLE001 - Redis 不可用降级
            _logger.warning("清理对话记忆失败，已跳过：%s", type(exc).__name__)

    async def close(self) -> None:
        with contextlib.suppress(Exception):
            await self._client.aclose()


def create_redis_client(settings: Settings) -> Redis:
    """按配置创建异步 Redis 客户端；未配置时抛 ``RuntimeError``。"""
    if not settings.redis_url:
        raise RuntimeError("REDIS_URL 未配置")
    return Redis.from_url(
        settings.redis_url.get_secret_value(),
        protocol=2,
        decode_responses=False,
        socket_connect_timeout=3,
        socket_timeout=3,
    )


def build_redis_store(settings: Settings) -> RedisStore:
    return RedisStore(create_redis_client(settings), settings.redis_chat_memory_ttl_seconds)

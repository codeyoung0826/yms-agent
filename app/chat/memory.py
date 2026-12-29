"""会话记忆（FR-CHAT-004 / BR-CHAT-003）。

- 每轮对话开始清空、结束时清空；不依赖模型记忆实现多轮上下文。
- 窗口上限 ``CHAT_MEMORY_MAX_MESSAGES``（40），写入 Redis 时带 7 天 TTL（保留契约）。
- Redis 不可用时降级为无记忆，不阻塞对话。
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

from app.core.constants import CHAT_MEMORY_MAX_MESSAGES

_logger = logging.getLogger("yms_agent.chat.memory")


class ChatMemoryStore(Protocol):
    async def get_chat_memory(self, session_id: str) -> list[dict[str, Any]]: ...

    async def save_chat_memory(self, session_id: str, messages: list[dict[str, Any]]) -> None: ...

    async def clear_chat_memory(self, session_id: str) -> None: ...


class ChatMemory:
    """Redis 会话记忆封装；每轮开始/结束清空，轮内写入受窗口上限约束。"""

    def __init__(self, store: ChatMemoryStore, *, max_messages: int = CHAT_MEMORY_MAX_MESSAGES) -> None:
        self._store = store
        self._max_messages = max_messages

    async def begin(self, session_id: str) -> None:
        """每轮开始：清空会话记忆；Redis 故障只 WARN 不阻塞对话。"""
        try:
            await self._store.clear_chat_memory(session_id)
        except Exception as exc:  # noqa: BLE001 - 记忆不可用降级
            _logger.warning("清空对话记忆失败，已降级：%s", type(exc).__name__)

    async def load(self, session_id: str) -> list[dict[str, Any]]:
        try:
            messages = await self._store.get_chat_memory(session_id)
        except Exception as exc:  # noqa: BLE001 - 记忆不可用降级
            _logger.warning("读取对话记忆失败，已降级：%s", type(exc).__name__)
            return []
        return messages[-self._max_messages :]

    async def save_messages(self, session_id: str, messages: list[dict[str, Any]]) -> None:
        """写入会话记忆，自动裁剪至窗口上限（保留最近的消息）。"""
        if not messages:
            return
        trimmed = messages[-self._max_messages :]
        try:
            await self._store.save_chat_memory(session_id, trimmed)
        except Exception as exc:  # noqa: BLE001 - 记忆不可用降级
            _logger.warning("写入对话记忆失败，已降级：%s", type(exc).__name__)

    async def end(self, session_id: str) -> None:
        """每轮结束：清空会话记忆；Redis 故障只 WARN 不阻塞对话。"""
        try:
            await self._store.clear_chat_memory(session_id)
        except Exception as exc:  # noqa: BLE001 - 记忆不可用降级
            _logger.warning("清空对话记忆失败，已降级：%s", type(exc).__name__)

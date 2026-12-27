"""对话相关 DTO（SRS 3.2 / 3.3）。"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.constants import MESSAGE_MAX_LENGTH, MESSAGE_MIN_LENGTH, SESSION_ID_MAX_LENGTH


class ResponseMode(StrEnum):
    """响应模式；本期固定 TEXT_ONLY，其余枚举保留但不承诺前端契约。"""

    DATA_ONLY = "DATA_ONLY"
    TEXT_ONLY = "TEXT_ONLY"
    CHART_ONLY = "CHART_ONLY"
    TEXT_AND_CHART = "TEXT_AND_CHART"


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sessionId: str | None = Field(
        default=None,
        max_length=SESSION_ID_MAX_LENGTH,
        description="会话 ID，可选，最长 64 字符；空串视为未提供",
    )
    message: str = Field(
        min_length=MESSAGE_MIN_LENGTH,
        max_length=MESSAGE_MAX_LENGTH,
        description="用户消息，1~4000 字符，纯空白视为空",
    )

    @field_validator("message")
    @classmethod
    def _message_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message cannot be blank")
        return value

    @field_validator("sessionId")
    @classmethod
    def _normalize_session_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed or None


class ChatCitation(BaseModel):
    source: str
    documentName: str
    blockType: str  # TEXT | TABLE | IMAGE
    pageNo: int | None = None
    chunkIndex: int = 0
    blockIndex: int = 0
    locator: str = ""
    position: str = ""
    processor: str = ""
    score: float = 0.0
    preview: str = ""


class ChatDetailResult(BaseModel):
    sessionId: str
    answer: str
    termHit: bool = False
    termHitCount: int = 0
    ragHitCount: int = 0
    citations: list[ChatCitation] = Field(default_factory=list)


class ChatDonePayload(BaseModel):
    """`done` 事件 payload；``toolResults`` 可选，无工具调用时不输出。"""

    sessionId: str
    answer: str
    appliedMode: str = ResponseMode.TEXT_ONLY.value
    toolResults: list[Any] | None = None
    ragHitCount: int = 0
    ragConfidence: float = 0.0
    citations: list[ChatCitation] = Field(default_factory=list)

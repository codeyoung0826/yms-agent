"""契约常量与业务阈值。

来源：`docs/requirements/FINAL-SRS-YMS-Agent-v1.0.md` 3.3 / 3.4 / 3.9。

约定（技术方案 2.5）：
- 业务调参（阈值、权重、预算、分块）固定在本文件，不进环境变量，避免每台机器漂移。
- 环境变量只承载地址、端口、凭证、路径与运行开关，见 ``app.core.config``。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final

# ---------------------------------------------------------------------------
# 错误码（SRS 3.4：10 个对外错误码）
# ---------------------------------------------------------------------------


class ErrorCode(StrEnum):
    """对外错误码。

    前 10 个为 SRS 固定契约，不得增删或改名。
    ``NOT_IMPLEMENTED`` 仅用于 IN-01 骨架期的占位端点，属于开发脚手架，
    必须在对应迭代落地后移除，不得进入正式对外契约。
    """

    VALIDATION_ERROR = "VALIDATION_ERROR"
    BAD_REQUEST = "BAD_REQUEST"
    MISSING_PARAMETER = "MISSING_PARAMETER"
    INVALID_PARAMETER_TYPE = "INVALID_PARAMETER_TYPE"
    INVALID_REQUEST_BODY = "INVALID_REQUEST_BODY"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    UNSUPPORTED_MEDIA_TYPE = "UNSUPPORTED_MEDIA_TYPE"
    DOWNSTREAM_ERROR = "DOWNSTREAM_ERROR"
    INTERNAL_ERROR = "INTERNAL_ERROR"

    # 脚手架专用，SRS 契约之外（见类文档）
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"


SRS_ERROR_CODES: Final[frozenset[ErrorCode]] = frozenset(
    {
        ErrorCode.VALIDATION_ERROR,
        ErrorCode.BAD_REQUEST,
        ErrorCode.MISSING_PARAMETER,
        ErrorCode.INVALID_PARAMETER_TYPE,
        ErrorCode.INVALID_REQUEST_BODY,
        ErrorCode.NOT_FOUND,
        ErrorCode.METHOD_NOT_ALLOWED,
        ErrorCode.UNSUPPORTED_MEDIA_TYPE,
        ErrorCode.DOWNSTREAM_ERROR,
        ErrorCode.INTERNAL_ERROR,
    }
)

ERROR_HTTP_STATUS: Final[dict[ErrorCode, int]] = {
    ErrorCode.VALIDATION_ERROR: 400,
    ErrorCode.BAD_REQUEST: 400,
    ErrorCode.MISSING_PARAMETER: 400,
    ErrorCode.INVALID_PARAMETER_TYPE: 400,
    ErrorCode.INVALID_REQUEST_BODY: 400,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.METHOD_NOT_ALLOWED: 405,
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: 415,
    ErrorCode.DOWNSTREAM_ERROR: 502,
    ErrorCode.INTERNAL_ERROR: 500,
    ErrorCode.NOT_IMPLEMENTED: 501,
}

# ---------------------------------------------------------------------------
# SSE 契约（SRS 3.3：8 类事件；禁止心跳/注释行）
# ---------------------------------------------------------------------------

SSE_EVENT_NAMES: Final[frozenset[str]] = frozenset(
    {
        "status",
        "thinking",
        "session",
        "tool_call",
        "tool_done",
        "delta",
        "done",
        "error",
    }
)

SSE_TOOL_RESULT_MAX_CHARS: Final[int] = 500

SSE_RESPONSE_HEADERS: Final[dict[str, str]] = {
    "Content-Type": "text/event-stream; charset=utf-8",
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}

# ---------------------------------------------------------------------------
# 会话与消息（SRS 3.9 / FR-CHAT-003）
# ---------------------------------------------------------------------------

MESSAGE_MIN_LENGTH: Final[int] = 1
MESSAGE_MAX_LENGTH: Final[int] = 4000
SESSION_ID_MAX_LENGTH: Final[int] = 64
CHAT_MEMORY_MAX_MESSAGES: Final[int] = 40

# ---------------------------------------------------------------------------
# 上下文头与日志（SRS 3.5 / BR-OPS-002/003/004）
# ---------------------------------------------------------------------------

TRACE_HEADER_ALIASES: Final[tuple[str, ...]] = ("x-trace-id", "traceid", "x-b3-traceid")
SESSION_HEADER_ALIASES: Final[tuple[str, ...]] = ("x-session-id", "sessionid")
USER_HEADER_ALIASES: Final[tuple[str, ...]] = ("x-user-id", "userid")
TENANT_HEADER_ALIASES: Final[tuple[str, ...]] = ("x-tenant-id", "tenantid")

CONTEXT_VALUE_MAX_LENGTH: Final[int] = 128
SLOW_REQUEST_THRESHOLD_MS: Final[int] = 1000
HEALTH_CACHE_TTL_SECONDS: Final[float] = 5.0
HEALTH_CHECK_TIMEOUT_SECONDS: Final[float] = 2.0
SHUTDOWN_GRACE_SECONDS: Final[int] = 20

# ---------------------------------------------------------------------------
# Prompt 预算（SRS 3.9 / BR-ROUTE-007）
# ---------------------------------------------------------------------------

PROMPT_TOTAL_BUDGET: Final[int] = 16_000
PROMPT_BUDGET_QUESTION: Final[int] = 1_800
PROMPT_BUDGET_NORMALIZED: Final[int] = 1_600
PROMPT_BUDGET_TERM: Final[int] = 1_200
PROMPT_BUDGET_TIME: Final[int] = 500
PROMPT_BUDGET_CANDIDATES: Final[int] = 1_800
PROMPT_BUDGET_ROUTE: Final[int] = 1_800
PROMPT_BUDGET_POLICY: Final[int] = 900

# ---------------------------------------------------------------------------
# RAG（SRS 3.9）
# ---------------------------------------------------------------------------

RAG_CHUNK_SIZE: Final[int] = 500
RAG_CHUNK_OVERLAP: Final[int] = 80
RAG_TABLE_CHUNK_MIN: Final[int] = 180
RAG_TABLE_CHUNK_MAX: Final[int] = 320
RAG_IMAGE_CHUNK_MIN: Final[int] = 120
RAG_IMAGE_CHUNK_MAX: Final[int] = 260
RAG_VECTOR_RECALL: Final[int] = 50
RAG_KEYWORD_RECALL: Final[int] = 50
RAG_RRF_K: Final[int] = 60
RAG_RERANK_TOP_N: Final[int] = 12
RAG_RERANK_MIN_SCORE: Final[float] = 0.70
RAG_RERANK_MIN_CONFIDENCE: Final[float] = 0.25
RAG_CONTEXT_TOP_K: Final[int] = 6
RAG_CONTEXT_MAX_CHARS: Final[int] = 4_200

# ---------------------------------------------------------------------------
# API 路由（SRS 3.9 / BR-ROUTE-004）
# ---------------------------------------------------------------------------

API_RECALL_TOP_N: Final[int] = 5
API_RECALL_VECTOR_TOP_N: Final[int] = 5
API_FUSION_WEIGHT_RECALL: Final[float] = 0.30
API_FUSION_WEIGHT_LLM: Final[float] = 0.55
API_FUSION_WEIGHT_COVERAGE: Final[float] = 0.15
API_HIGH_CONFIDENCE: Final[float] = 0.72
API_HIGH_CONFIDENCE_MARGIN: Final[float] = 0.08

# ---------------------------------------------------------------------------
# 决策门控（SRS 3.9 / BR-ROUTE-005）
# ---------------------------------------------------------------------------

GATE_TOOL_THRESHOLD: Final[float] = 0.78
GATE_KNOWLEDGE_THRESHOLD: Final[float] = 0.68
GATE_MIXED_TOOL_THRESHOLD: Final[float] = 0.62
GATE_MIXED_KNOWLEDGE_THRESHOLD: Final[float] = 0.58
GATE_LLM_THRESHOLD: Final[float] = 0.60

# ---------------------------------------------------------------------------
# 看板（SRS 3.9 / 看板契约）
# ---------------------------------------------------------------------------

DASHBOARD_INTENT_LLM_THRESHOLD: Final[float] = 0.55
DASHBOARD_COMMAND_LLM_THRESHOLD: Final[float] = 0.45
DASHBOARD_LAYOUT_COLUMNS: Final[int] = 24
DASHBOARD_TEMPLATE_KINDS: Final[int] = 22
PENDING_DASHBOARD_TTL_SECONDS: Final[int] = 15 * 60
DASHBOARD_STATE_TTL_SECONDS: Final[int] = 6 * 3600

# ---------------------------------------------------------------------------
# 数据集（SRS 3.9 / 决策 D-07 O-04）
# ---------------------------------------------------------------------------

DATASET_PAGE_SIZE: Final[int] = 1000
DATASET_MAX_PAGES: Final[int] = 500
DATASET_IDEMPOTENCY_TTL_SECONDS: Final[int] = 2 * 3600

# ---------------------------------------------------------------------------
# 导出（SRS 3.9）
# ---------------------------------------------------------------------------

EXPORT_RETENTION_DAYS: Final[int] = 3
EXPORT_PRESIGN_EXPIRES_SECONDS: Final[int] = 24 * 3600

# ---------------------------------------------------------------------------
# 术语（SRS 3.9）
# ---------------------------------------------------------------------------

TERM_LEARN_MAX_PER_MESSAGE: Final[int] = 2
TERM_GLOSSARY_MAX_ITEMS: Final[int] = 12
TERM_GLOSSARY_MAX_CHARS: Final[int] = 1_200
TERM_CACHE_LOCAL_TTL_SECONDS: Final[int] = 30 * 60
TERM_CACHE_REDIS_TTL_SECONDS: Final[int] = 12 * 3600

# ---------------------------------------------------------------------------
# 进程内状态与线程池（SRS 3.9 / 技术方案 13.3）
# ---------------------------------------------------------------------------

TASK_STATE_TTL_SECONDS: Final[int] = 6 * 3600
CHART_CONTEXT_TTL_SECONDS: Final[int] = 6 * 3600
IN_MEMORY_STORE_MAX_ITEMS: Final[int] = 10_000
STREAM_QUEUE_CAPACITY: Final[int] = 800
PREPARE_QUEUE_CAPACITY: Final[int] = 1_200

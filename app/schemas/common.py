"""对外通用契约定义（SRS 3.2 / 3.5）。

字段名与大小写必须与 SRS / 前端一致，禁止自动 snake_case 转换。
"""

from __future__ import annotations

from typing import Final

from pydantic import BaseModel

# ---------------------------------------------------------------------------
# 上下文头契约（SRS 3.5）：别名按优先级排列，解析逻辑见 ``app.core.context``
# ---------------------------------------------------------------------------

TRACE_HEADER_ALIASES: Final[tuple[str, ...]] = ("x-trace-id", "traceid", "x-b3-traceid")
SESSION_HEADER_ALIASES: Final[tuple[str, ...]] = ("x-session-id", "sessionid")
USER_HEADER_ALIASES: Final[tuple[str, ...]] = ("x-user-id", "userid")
TENANT_HEADER_ALIASES: Final[tuple[str, ...]] = ("x-tenant-id", "tenantid")


class ErrorResponse(BaseModel):
    code: str
    message: str
    path: str
    traceId: str
    timestamp: str


class FileResult(BaseModel):
    responseType: str = "FILE"
    apiName: str | None = None
    status: str = "OK"
    storageType: str  # MINIO | LOCAL
    fileName: str
    contentType: str
    size: int
    downloadUrl: str
    bucket: str | None = None
    objectKey: str | None = None
    localPath: str | None = None

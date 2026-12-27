"""对外 DTO 公共定义（SRS 3.2）。

字段名与大小写必须与 SRS / 前端一致，禁止自动 snake_case 转换。
"""

from __future__ import annotations

from pydantic import BaseModel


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

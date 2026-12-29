# yms-agent 技术方案

> 版本：v1.1（2026-12-23 技术评审与决策定稿）
> 日期：2026-12-23
> 项目名称：`yms-agent`
> 项目根目录：`D:\Work3-py\glorysoft\yms-agent`
> 需求基线：`2155/prd/FINAL-SRS-YMS-Agent-v1.0.md`（下称“SRS”）
> Java 参考：`2155/dev` 分支 `1bb79af`
> 读者：Python 开发、测试、运维、架构评审

---

## 0. 文档定位

### 0.1 这份文档解决什么

这是一份**技术交底**，回答“用什么技术、怎么分层、关键流程怎么实现、怎么测试、按什么顺序交付”。

它不替代 SRS：

| 冲突类型 | 以谁为准 |
|---|---|
| 业务行为、字段、阈值、验收 | SRS |
| 技术选型、模块划分、实现方式 | 本文档 |
| Java 代码与 SRS 冲突 | SRS |
| 本文档与 SRS 冲突 | SRS |

### 0.2 核心目标

1. 用 Python 重写 YMS Agent 后端，保持 HTTP/SSE 契约兼容。
2. 保持用户可感知行为等价：路由、查询、数据集、看板、RAG、术语、导出。
3. 单实例、可本地联调、可容器化/裸机部署。
4. 让开发人员不读 Java 代码也能完成实现。

### 0.3 非目标

- 不逐行复刻 Java 类结构。
- 不保留 Spring、LangChain4j、Caffeine、Resilience4j、Tomcat。
- 不迁移旧业务数据、旧会话、旧向量索引。
- 不实现登录/权限/网关鉴权。
- 不在本期实现多实例分布式状态。
- 不把 PPT 导出作为 P0/P1 阻塞项。

### 0.4 设计原则

1. **契约先冻结**：16 个端点、8 类 SSE、10 个错误码、12 个下游 API、Dashboard JSON 字段先固化。
2. **确定性优先**：能规则判定的，不交给 LLM；LLM 只做语义补充和兜底。
3. **短路优先**：续问 → 单轮 STDF → 看板 → 通用链路，顺序不可变。
4. **失败可降级**：LLM、RAG、Redis、MinIO 任一失败，不应导致整个服务不可用。
5. **状态显式化**：不依赖模型记忆做多轮；跨轮状态放显式 Store，带 TTL。
6. **写接口保守**：不自动重试；`workflowOnly` 硬拦截。
7. **可观测**：traceId 全链路、工具调用可追踪、慢请求有 WARN。
8. **单实例约束**：`workers=1`；进程内状态是设计前提，不是临时妥协。

### 0.5 评审结论（2026-12-23）

本方案已完成技术评审并定稿（2026-12-23）。评审范围为技术选型、模块划分、契约实现、关键流程、数据模型、测试策略、迭代顺序；第 17.2 节 6 项待定项按代理决策方式全部转为已决策（D-07），实现按第 17.2 节“决策”列执行。评审由开发侧完成（AI 辅助），不代表运维/安全/管理层对生产网络、证书、人员等外部事项的签字。决策记录见 `03-decision-record-2026-12-23.md`。

---

## 1. 方案总览

### 1.1 运行时拓扑

```mermaid
flowchart LR
    FE[前端/业务系统] -->|HTTPS + SSE| NG[Nginx 443]
    NG -->|127.0.0.1:18080| APP[FastAPI 应用]
    APP -->|OpenAI 兼容| LLM[DeepSeek]
    APP -->|HTTP| YMS[YMS 下游 12 接口]
    APP -->|SQL/pgvector| PG[(PostgreSQL 16)]
    APP -->|KV| RD[(Redis 7)]
    APP -->|S3| MO[(MinIO)]
    APP -->|本地兜底| FS[(/data/exports)]
    OPS[运维] -->|health/reload/reindex| NG
```

### 1.2 技术选型

| 能力 | 选型 | 理由 |
|---|---|---|
| Web/API | FastAPI + Uvicorn | 原生 ASGI、SSE 简单、Pydantic 校验 |
| 数据校验 | Pydantic v2 | 字段名/限制与 SRS 对齐 |
| 配置 | pydantic-settings + `.env` | 环境变量覆盖、类型校验 |
| HTTP 客户端 | httpx.AsyncClient | 异步、连接池、超时、流式 |
| LLM | OpenAI Python SDK，指向 DeepSeek | OpenAI 兼容，工具调用协议稳定 |
| 工具编排 | 手写 ToolLoop | 可控轮次、可注入策略、易测试 |
| Embedding | sentence-transformers + bge-small-zh-v1.5 | 本地 CPU、512 维、无外部依赖 |
| 关系库 | SQLAlchemy 2.0 async + asyncpg | 迁移、事务、连接池 |
| 向量 | pgvector + `vector(512)` | 与旧 Schema 兼容 |
| 缓存/状态 | Redis 7 + 进程内 TTLStore | 对话/术语缓存；单实例状态 |
| 对象存储 | boto3（S3 协议） | 预签名、分页列举、MinIO 兼容 |
| 韧性 | tenacity + 自研熔断器 | 语义可控；写接口禁用重试 |
| 调度 | APScheduler AsyncIOScheduler | 进程内、单实例足够 |
| 文档解析 | PyMuPDF / python-docx / openpyxl / python-pptx | 覆盖 PDF/Word/Excel/PPT |
| OCR | pytesseract（可选，默认关闭） | Phase 1 关闭，避免系统依赖 |
| 日志 | stdlib logging + contextvars | 无额外依赖，字段可控 |
| 测试 | pytest + pytest-asyncio + respx | 契约/集成/故障注入 |

### 1.3 关键技术决策

| 编号 | 决策 | 取舍 |
|---|---|---|
| T-01 | FastAPI 单进程 Uvicorn，`workers=1` | 进程内状态简单；多实例需改 Redis |
| T-02 | 手写工具循环，不用 LangChain Agent | 轮次、超时、工具收窄、错误可控 |
| T-03 | LLM 流式工具调用；不支持时降级两阶段 | 首选单次流式，减少一次生成；异常时非流式决策 + 流式回答 |
| T-04 | Embedding 在进程内线程池执行 | 避免额外服务；用信号量限制并发 |
| T-05 | 幂等放 Redis | 重启后仍能防重复；TTL 2h |
| T-06 | 任务/图表/看板/待补全放进程内 | 与 SRS 单实例语义一致；过期静默降级 |
| T-07 | 词法召回用 pg_trgm + 中文 n-gram | 不强依赖 zhparser；可后续切换 |
| T-08 | 导出优先 MinIO，失败写本地 | SRS 契约；本地下载路径严格校验 |
| T-09 | 调度器进程内运行 | 单实例无重复执行；多实例需加锁 |
| T-10 | Nginx 终止 TLS，应用只监听回环 | 无应用鉴权下的最小暴露面 |

### 1.4 与 Java 分层的对应

| Java 层 | Python 层 | 说明 |
|---|---|---|
| `interfaces` / Controller | `app/api` | 路由、DTO、SSE、错误 |
| `application` / Service | `app/chat`、`app/routing`、`app/dataset`、`app/dashboard`、`app/rag`、`app/term` | 用例编排 |
| `domain` | `app/schemas`、各模块的 `models.py` | 领域对象、枚举、规则 |
| `adapter` | `app/tools`、`app/storage`、`app/llm` | 下游、DB、Redis、MinIO、模型 |
| `config` | `app/core/config.py` | 配置 |
| `common` | `app/core`、`app/observability` | 上下文、日志、异常、工具函数 |

---

## 2. 工程结构

### 2.1 根目录

```text
D:\Work3-py\glorysoft\yms-agent\
├─ pyproject.toml
├─ uv.lock
├─ .env.example
├─ README.md
├─ app\
│  ├─ main.py
│  ├─ api\
│  │  ├─ deps.py
│  │  ├─ errors.py
│  │  └─ routers\
│  │     ├─ chat.py
│  │     ├─ rag.py
│  │     ├─ apis.py
│  │     ├─ terms.py
│  │     ├─ files.py
│  │     └─ health.py
│  ├─ core\
│  │  ├─ config.py
│  │  ├─ constants.py
│  │  ├─ context.py
│  │  ├─ lifespan.py
│  │  ├─ logging.py
│  │  ├─ sse.py
│  │  ├─ locks.py
│  │  └─ ttl_store.py
│  ├─ schemas\
│  │  ├─ common.py
│  │  ├─ chat.py
│  │  ├─ api.py
│  │  ├─ dataset.py
│  │  ├─ dashboard.py
│  │  ├─ rag.py
│  │  └─ term.py
│  ├─ chat\
│  │  ├─ orchestration.py
│  │  ├─ short_circuit.py
│  │  ├─ follow_up.py
│  │  ├─ single_turn_stdf.py
│  │  ├─ detail.py
│  │  ├─ memory.py
│  │  └─ postprocess.py
│  ├─ routing\
│  │  ├─ preparation.py
│  │  ├─ term_enricher.py
│  │  ├─ api_catalog.py
│  │  ├─ api_recall.py
│  │  ├─ llm_rerank.py
│  │  ├─ fusion.py
│  │  ├─ gate.py
│  │  ├─ llm_route.py
│  │  ├─ param_extract.py
│  │  ├─ param_merge.py
│  │  ├─ time_range.py
│  │  └─ prompt_budget.py
│  ├─ tools\
│  │  ├─ registry.py
│  │  ├─ dispatcher.py
│  │  ├─ builtin.py
│  │  ├─ downstream.py
│  │  ├─ resilience.py
│  │  ├─ compressor.py
│  │  └─ file_response.py
│  ├─ rag\
│  │  ├─ pipeline.py
│  │  ├─ scanner.py
│  │  ├─ parser.py
│  │  ├─ cleaner.py
│  │  ├─ chunker.py
│  │  ├─ embedder.py
│  │  ├─ repository.py
│  │  ├─ recall.py
│  │  ├─ rerank.py
│  │  └─ context.py
│  ├─ dataset\
│  │  ├─ action_split.py
│  │  ├─ workflow.py
│  │  ├─ pagination.py
│  │  ├─ same_name.py
│  │  └─ idempotency.py
│  ├─ dashboard\
│  │  ├─ command.py
│  │  ├─ dataset_resolver.py
│  │  ├─ batch_testitem.py
│  │  ├─ template_repo.py
│  │  ├─ layout.py
│  │  ├─ binder.py
│  │  ├─ parameter.py
│  │  ├─ save.py
│  │  ├─ state.py
│  │  ├─ pending.py
│  │  └─ ppt.py
│  ├─ export\
│  │  ├─ storage.py
│  │  ├─ local_files.py
│  │  └─ cleanup.py
│  ├─ term\
│  │  ├─ service.py
│  │  ├─ repository.py
│  │  ├─ cache.py
│  │  ├─ rules.py
│  │  └─ learner.py
│  ├─ llm\
│  │  ├─ client.py
│  │  ├─ prompts.py
│  │  ├─ json_repair.py
│  │  └─ tool_loop.py
│  ├─ storage\
│  │  ├─ db.py
│  │  ├─ redis.py
│  │  ├─ minio.py
│  │  └─ migrations.py
│  └─ observability\
│     ├─ trace.py
│     ├─ health.py
│     └─ metrics.py
├─ assets\
│  ├─ prompts\           # 9 个 Prompt
│  └─ models\bge-small-zh-v1.5\
├─ apis\                 # 12 个 API 定义 JSON
├─ terms\                # 术语与规则 JSON
├─ templates\dashboard\  # 23 个模板 / 22 类
├─ migrations\           # Alembic
├─ tests\
│  ├─ contract\
│  ├─ unit\
│  ├─ integration\
│  ├─ regression\
│  └─ fixtures\
└─ scripts\
   ├─ init_db.py
   ├─ download_model.py
   └─ verify_env.py
```

### 2.2 模块职责

| 模块 | 职责 | 不做什么 |
|---|---|---|
| `api` | 路由、参数校验、SSE 编码、错误映射 | 不写业务规则 |
| `chat` | 对话编排、短路、后处理 | 不直接访问下游/DB |
| `routing` | 术语、召回、重排、门控、参数 | 不执行工具 |
| `tools` | 工具注册、下游调用、文件、压缩 | 不做意图判断 |
| `rag` | 索引、召回、重排、上下文、引用 | 不生成最终回答 |
| `dataset` | 动作拆分、分页、保存、幂等 | 不生成看板 |
| `dashboard` | 指令、模板、绑定、保存、状态 | 不直接调模型 |
| `export` | MinIO/本地存储、预签名、清理 | 不决定业务 |
| `term` | 归一、学习、规则、缓存 | 不干预路由策略 |
| `llm` | 客户端、Prompt、JSON 容错、工具循环 | 不写业务分支 |
| `storage` | DB/Redis/MinIO 连接与仓储 | 不写用例 |
| `observability` | traceId、日志、健康、指标 | 不改业务 |

### 2.3 依赖清单（建议）

```text
fastapi
uvicorn[standard]
pydantic
pydantic-settings
httpx
openai
redis
sqlalchemy[asyncio]
asyncpg
alembic
pgvector
boto3
sentence-transformers
torch
pymupdf
python-docx
openpyxl
python-pptx
pillow
pytesseract        # 可选
tenacity
apscheduler
orjson
cachetools
python-multipart   # 如调试页需要表单
```

> 同步阻塞库必须放线程池：`sentence-transformers`、`boto3`、PyMuPDF/python-docx/openpyxl/python-pptx 解析，统一用 `asyncio.to_thread()` 或专用 `ThreadPoolExecutor`，不要在事件循环里直接调用。

测试依赖：

```text
pytest
pytest-asyncio
respx
pytest-cov
```

> 不建议引入 LangChain/LlamaIndex 作为主链路。它们可以用于实验，但生产工具循环用 `app/llm/tool_loop.py`，避免黑盒行为。

### 2.4 启动与关闭

```python
# app/main.py（结构示意）
from contextlib import asynccontextmanager
from fastapi import FastAPI

@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_logging()
    await init_db()
    await init_redis()
    await init_minio()
    await load_prompts()
    await load_api_catalog()
    await load_terms_and_rules()
    await load_dashboard_templates()
    await warmup_embedding()          # 可选；失败不阻塞
    start_scheduler()                 # 导出清理
    if settings.rag_sync_on_startup:
        app.state.rag_task = asyncio.create_task(run_startup_index())
    yield
    await shutdown(app)               # 停止接收 → 等待在途 ≤20s → 关闭客户端

app = FastAPI(lifespan=lifespan, title="yms-agent")
```

启动顺序要求：

1. 配置校验失败 → 直接退出，不进入半可用状态。
2. Prompt/模板/API 目录缺失 → 启动失败（这是契约资产）。
3. RAG 同步、模型预热 → 后台执行，不阻塞启动。
4. Redis/MinIO 不可用 → 记录错误，服务可启动；相关能力降级。

### 2.5 配置分层

| 层 | 位置 | 内容 |
|---|---|---|
| 默认值 | `app/core/constants.py` | SRS 3.9 的固定阈值、权重、预算 |
| 环境配置 | `.env` / `/etc/yms-agent/agent.env` | 地址、账号、密钥、路径 |
| 运行开关 | 环境变量 | `APP_ENV`、`RAG_SYNC_ON_STARTUP`、`OCR_ENABLED` |

规则：

- 业务调参（权重、阈值、分块）不进环境变量，避免每台机器漂移。
- 密钥只从环境变量读取；Pydantic `SecretStr`。
- `APP_ENV=prod` 时关闭调试页、禁止 `--reload`、日志级别不低于 INFO。
- 配置对象在启动时做一次校验；后续只读。

---

## 3. 契约层

### 3.1 端点与路由

| 方法 | 路径 | 处理器 | 说明 |
|---|---|---|---|
| POST | `/api/agent/chat/stream` | `chat.stream` | SSE |
| POST | `/api/agent/chat/detail` | `chat.detail` | 同步 JSON |
| POST | `/api/agent/rag/reindex` | `rag.reindex` | 管理 |
| GET | `/api/agent/rag/stats` | `rag.stats` | 管理 |
| GET | `/api/agent/rag/retrieve` | `rag.retrieve` | 管理/调试 |
| POST | `/api/agent/apis/reload` | `apis.reload` | 管理 |
| GET | `/api/agent/apis/stats` | `apis.stats` | 管理 |
| POST | `/api/agent/terms/reload` | `terms.reload` | 管理 |
| GET | `/api/agent/terms/stats` | `terms.stats` | 管理 |
| POST | `/api/agent/terms/rules/reload` | `terms.reload_rules` | 管理 |
| GET | `/api/agent/terms/rules/stats` | `terms.rule_stats` | 管理 |
| POST | `/api/agent/terms/upsert` | `terms.upsert` | 管理 |
| GET | `/api/agent/terms/enrich` | `terms.enrich` | 管理/调试 |
| POST | `/api/agent/terms/learn` | `terms.learn` | 管理 |
| POST | `/api/agent/terms/batch-upsert` | `terms.batch_upsert` | 管理 |
| GET | `/api/agent/files/local` | `files.local` | 下载 |
| GET | `/actuator/health` | `health.actuator` | 兼容 |
| GET | `/health` | `health.simple` | 可选 |

> 管理端点不实现应用鉴权，由 Nginx/安全组限制到管理员网段。

### 3.2 DTO

```python
# app/schemas/chat.py
from pydantic import BaseModel, Field

class ChatRequest(BaseModel):
    sessionId: str | None = Field(default=None, max_length=64)
    message: str = Field(min_length=1, max_length=4000)

class ChatCitation(BaseModel):
    source: str
    documentName: str
    blockType: str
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
    citations: list[ChatCitation] = []
```

```python
# app/schemas/common.py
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
    storageType: str              # MINIO | LOCAL
    fileName: str
    contentType: str
    size: int
    downloadUrl: str
    bucket: str | None = None
    objectKey: str | None = None
    localPath: str | None = None
```

字段名大小写必须与 SRS/前端一致；不要用 Python 的 `snake_case` 自动转换对外 JSON。

### 3.3 SSE 实现

```python
# app/core/sse.py
def sse_event(event: str, data: dict) -> bytes:
    return f"event: {event}\ndata: {orjson.dumps(data).decode()}\n\n".encode()
```

要求：

1. 响应头：

```text
Content-Type: text/event-stream; charset=utf-8
Cache-Control: no-cache
Connection: keep-alive
X-Accel-Buffering: no
```

2. 每个事件立即 `await response.send()` / `yield`，不攒批。
3. 事件顺序（严格按 SRS FR-CHAT-001）：

```text
status(prepare)
thinking?            # 模型有思考内容时
session
tool_call -> tool_done   # 可多组
delta*               # 逐字/逐块
done
```

异常：

```text
error {message}
```

`error` 之后不再发 `done`。客户端断开时停止生产、清理任务，不抛未处理异常。

4. 事件 payload：

| 事件 | payload |
|---|---|
| `status` | `{stage, message}` |
| `thinking` | `{delta}` |
| `session` | `{sessionId}` |
| `tool_call` | `{name, arguments}` |
| `tool_done` | `{name, failed, result}`；`result` 截断 500 字符 |
| `delta` | `{delta}` |
| `done` | `{sessionId, answer, appliedMode, toolResults?, ragHitCount, ragConfidence, citations}` |
| `error` | `{message}` |

5. 心跳：**禁止发送 SSE 心跳/注释行**。只发 8 类契约事件；长耗时阶段由 `thinking`（模型思考内容）和 `tool_call/tool_done` 自然保活；Nginx `proxy_read_timeout` 设为 600s 覆盖静默期。不改变 8 类事件契约。

### 3.4 错误处理

统一异常处理器映射：

| 异常 | HTTP | code |
|---|---|---|
| Pydantic 校验失败 | 400 | `VALIDATION_ERROR` |
| JSON 解析失败 | 400 | `INVALID_REQUEST_BODY` |
| 缺少 query 参数 | 400 | `MISSING_PARAMETER` |
| 类型不匹配 | 400 | `INVALID_PARAMETER_TYPE` |
| 业务参数非法 | 400 | `BAD_REQUEST` |
| 路径不存在 | 404 | `NOT_FOUND` |
| 方法不支持 | 405 | `METHOD_NOT_ALLOWED` |
| Content-Type 不支持 | 415 | `UNSUPPORTED_MEDIA_TYPE` |
| 下游失败 | 502 | `DOWNSTREAM_ERROR` |
| 未预期 | 500 | `INTERNAL_ERROR` |

要求：

- 不返回堆栈、SQL、类名、下游原始敏感信息。
- `timestamp` 使用 ISO8601，带 `+08:00`。
- `traceId` 从 contextvar 取；没有则生成。
- SSE 请求中的参数错误：在建立流之前返回 400 JSON；已经建立流之后才发生的错误，用 `error` 事件。

### 3.5 Trace 与上下文

```python
# app/core/context.py
@dataclass
class RequestContext:
    trace_id: str
    session_id: str | None
    user_id: str | None
    tenant_id: str | None
    authorization: str | None

ctx: ContextVar[RequestContext | None] = ContextVar("request_ctx", default=None)
```

中间件：

1. 读取 `X-Trace-Id` / `traceId` / `X-B3-TraceId`，缺失生成 UUID。
2. 读取 `X-Session-Id` / `sessionId`、`X-User-Id` / `userId`、`X-Tenant-Id` / `tenantId`。
3. 写入 contextvar；响应头回写 `X-Trace-Id`。
4. 日志 filter 注入 traceId/sessionId/userId/tenantId。
5. httpx 请求钩子注入下游头；`Authorization` 原样透传，不记录。
6. 请求结束清理 contextvar，避免协程复用污染。

### 3.6 健康检查

`GET /actuator/health` 返回兼容结构：

```json
{
  "status": "UP",
  "components": {
    "db": {"status": "UP"},
    "redis": {"status": "UP"},
    "minio": {"status": "UP"},
    "llm": {"status": "UNKNOWN"},
    "rag": {"status": "UP"}
  }
}
```

规则：

- 结果缓存 5 秒，避免探针打爆依赖。
- `liveness` 只判断进程；`readiness` 判断 DB/Redis/MinIO。
- 依赖 DOWN 时整体可为 `DEGRADED` 或 `DOWN`，但进程仍存活；具体由部署探针区分。
- 不在此端点返回密钥、连接串。

---

## 4. 对话编排

### 4.1 主流程

```mermaid
flowchart TD
    A[POST /chat/stream] --> B[校验 + sessionId]
    B --> C[清理本轮记忆]
    C --> D[status/thinking]
    D --> E{短路链}
    E -->|续问| F[FollowUp]
    E -->|单轮 STDF| G[SingleTurnStdf]
    E -->|看板| H[Dashboard]
    E -->|未命中| I[通用链路]
    F --> J[后处理]
    G --> J
    H --> J
    I --> J
    J --> K[done / error]
```

### 4.2 短路链

顺序固定，命中即返回；异常直接返回错误，不继续下一条：

1. **续问工作流**：同 session 有任务状态/最近工具记录。
2. **单轮 STDF 工作流**：消息同时含查询与保存意图。
3. **看板直出**：消息含看板/图表/参数修改信号；PPT 导出意图排除。
4. **通用链路**：术语 → 并行准备 → 门控 → 工具循环 → 后处理。

实现：

```python
# app/chat/short_circuit.py
async def run_short_circuits(req, session, emit) -> WorkflowResult | None:
    for handler in (follow_up, single_turn_stdf, dashboard_direct):
        result = await handler.try_handle(req, session, emit)
        if result is not None:
            return result
    return None
```

注意：

- 短路 handler 必须自己判断“是否接管”，不能靠异常控制流程。
- 短路内部失败返回 `ERROR` 结果，不再落入通用链路。
- 写接口不建立续问状态；只有查询/可复用结果才建立。

### 4.3 通用链路

```text
1. 术语归一
2. 并行：时间范围推断 + RAG 检索 + API 语义召回
3. 参数抽取/继承/合并
4. API 重排 + 融合
5. 硬门控 → ExecutionPolicy
6. LLM 路由复核（可选）
7. 工具收窄
8. 组装 Prompt
9. LLM 工具循环
10. 后处理：压缩、对齐、引用筛选、上下文回写
```

并行实现：

```python
time_task = asyncio.create_task(infer_time_range(message))
rag_task = asyncio.create_task(rag.retrieve(query))
api_task = asyncio.create_task(api_recall.recall(query))
time_range, rag_ctx, api_candidates = await asyncio.gather(
    time_task, rag_task, api_task, return_exceptions=True
)
```

单个任务异常不拖垮整体：

- 时间推断失败 → 空时间范围。
- RAG 失败 → 空上下文，继续工具。
- API 召回失败 → 空候选，进入 RAG/LLM 兜底或澄清。

### 4.4 记忆与跨轮状态

按 SRS FR-CHAT-004：

- 每轮开始/结束清空本轮 `ChatMemory`。
- 不依赖模型记忆实现多轮。
- 跨轮靠显式 Store：

| Store | TTL | 内容 |
|---|---|---|
| `TaskStateStore` | 6h | 上一轮 API、参数、数据集名 |
| `ChartContextStore` | 6h | 最近工具调用、图表类型 |
| `SessionDashboardStateStore` | 6h | 当前看板/数据集/layout |
| `PendingDashboardTaskStore` | 15m | 待补全指令 |
| `IdempotencyStore`（Redis） | 2h | 保存操作结果 |

实现建议：

- `TTLStore` 用 `dict[key, (expire_at, value)]` + `asyncio.Lock`；每 60 秒清理过期项；最大 10,000 条，超限淘汰最旧。
- 同一 session 的写操作加 `asyncio.Lock`（`SessionLockManager`），避免并发串状态；读操作不加锁。
- 状态过期静默当作新任务，不返回错误。

### 4.5 同步详情

`/chat/detail`：

- 校验、清空本轮记忆。
- 尝试单轮 STDF 工作流；不触发续问/看板短路。
- 否则走通用链路，但最终不流式，返回 `ChatDetailResult`。
- 设置总超时（建议 120 秒）；超时返回 502/500 统一错误。
- 引用筛选与流式共用同一函数，避免两套逻辑。

### 4.6 响应模式

- 保留 `ResponseMode` 枚举：`DATA_ONLY` / `TEXT_ONLY` / `CHART_ONLY` / `TEXT_AND_CHART`。
- 当前固定 `TEXT_ONLY`；未知值回退 `TEXT_ONLY`。
- 不实现图表模式的额外前端契约，避免虚假承诺。

---

## 5. 路由与参数

### 5.1 预处理

`RoutingPreparation` 输出：

```python
@dataclass
class RoutingPreparation:
    original_message: str
    normalized_message: str
    glossary_prompt: str
    term_mappings: list[TermMapping]
    inferred_params: dict[str, Any]
    preferred_api_name: str | None
    time_range: str | None
    rag: RetrievalContext
    candidates: list[ApiCandidate]
```

步骤：

1. 术语归一（见 5.2）。
2. 读取历史任务状态；若有续问补丁且 confidence ≥0.70，复用上一轮参数并强制基础 API。
3. 并行时间/RAG/API 召回。
4. 参数抽取：LLM 结构化 + 规则补位；叠加历史参数。
5. 合并参数：追加/替换/删除。

### 5.2 术语归一

要求（SRS FR-ROUTE-005 / FR-TERM-002）：

1. 整句子串匹配，最长别名优先。
2. 再做 token 匹配。
3. 命中后 `markUsed`（异步累加 hit_count）。
4. 替换为标准词。
5. 生成术语表 Prompt，最多 12 条、1,200 字符。

实现细节：

- 别名排序：`sorted(aliases, key=len, reverse=True)`。
- 避免重复替换：记录已替换区间，防止“良率”再被“率”误替换。
- 大小写：英文别名统一 lower 比较，但保留原文替换。
- Redis 不可用：回源 DB；DB 也不可用：返回原消息，不阻塞。
- 缓存 key：`agent:term:alias:<alias>`；本地 LRU 30 分钟，Redis 12 小时。

### 5.3 API 目录

`apis/*.json` 加载为 `ApiDefinition`：

```python
class ApiParam(BaseModel):
    name: str
    in_: Literal["path", "query", "body"] = Field(alias="in")
    type: str = "string"
    required: bool = False
    fixed: Any | None = None
    default: Any | None = None
    aliases: list[str] = []
    description: str = ""

class ApiDefinition(BaseModel):
    name: str
    description: str
    method: Literal["GET", "POST", "PUT", "DELETE"]
    path: str
    params: list[ApiParam] = []
    operationType: Literal["READ", "WRITE"] = "READ"
    workflowOnly: bool = False
    workflowName: str | None = None
    responseType: Literal["JSON", "FILE"] = "JSON"
    responseMapping: dict[str, str] = {}
    paramAliases: dict[str, str] = {}
    enabled: bool = True
```

约束：

- `name` 唯一；重复时后者忽略并记录 WARN。
- `workflowOnly=true` 的 API 不进入模型可见工具枚举。
- 固定值优先于用户传入；默认值只补空。
- 热加载原子替换：新列表校验通过后整体 swap；失败保留旧列表。

### 5.4 召回、重排、融合

流程：

```text
Embedding 召回 top5
词法/别名召回 top5
合并去重
参数覆盖率计算
LLM 重排（候选 ≤12）
融合打分
取 top5
高置信判定
```

融合公式（SRS FR-ROUTE-008）：

```text
有 LLM：score = recall * 0.30 + llm * 0.55 + coverage * 0.15
无 LLM：score = recall * 0.70 + coverage * 0.30
高置信：confidence >= 0.72 且 (top1.score - top2.score) >= 0.08
```

实现注意：

- `recall` 归一化到 0–1；Embedding 余弦相似度做 min-max 或直接 clamp。
- `coverage` = 已抽取参数覆盖的必填/关键参数比例。
- LLM 返回 `{items:[{apiName,score,confidence}]}`；缺失项按 0 处理。
- LLM 失败：用召回+覆盖率排序，仍可选中，但标记 `llmFailed=true`。

### 5.5 决策门控

按 SRS FR-ROUTE-009 复现。主公式与阈值来自 SRS；下列加分/扣分为**建议初始值**，集中在 `constants.py`，用回归集校准，不得散落在业务代码里。

```text
toolScore = selected.confidence * 0.55 + selected.score * 0.25
+ 0.10 (高置信)          # 建议值，待校准
+ 0.08 (无缺参)          # 建议值，待校准
+ 0.08 (强实时意图)      # 建议值，待校准
+ 0.06 (实时意图)        # 建议值，待校准
- 0.15 * 缺参数量（封顶 0.30）  # 建议值，待校准

ragScore = rag.confidence * 0.75 + min(0.20, rag.hitCount * 0.04)
+ 0.10 (知识意图)        # 建议值，待校准
- 0.08
```

阈值：

| 条件 | 模式 |
|---|---|
| `toolScore >= 0.78` 且 `toolScore - ragScore >= 0.08` | `TOOL` |
| `ragScore >= 0.68` 且 `ragScore - toolScore >= 0.08` | `RAG` |
| 两者都 ≥ 0.62 / 0.58 | `MIXED` |
| 其他 | `UNCERTAIN` |

补充：

- 门控关闭：`MIXED` + 全工具。
- `forceClarify` 且 `UNCERTAIN`：返回澄清，不调用模型。
- `reason` 字段保留，便于日志与回归。

### 5.6 LLM 路由复核

输入：硬规则 `ExecutionPolicy`、候选、RAG 命中、消息。

输出：

```json
{"route":"TOOL|RAG|MIXED|UNCERTAIN","confidence":0.0,"toolScope":["apiName"],"reason":""}
```

规则：

- 解析失败或 `confidence < 0.60`：用硬规则。
- `TOOL`：只给相关工具；高置信时收窄到选中 API。
- `RAG`：RAG 无命中则降级 `TOOL` 或 `UNCERTAIN`。
- `MIXED`：工具 + RAG 上下文都注入。
- `EXECUTION_ONLY`：只给执行类工具，不给目录检索。
- LLM 异常静默回退，不向用户暴露。

### 5.7 参数抽取与合并

抽取顺序：

1. LLM 结构化抽取（JSON Schema 约束）。
2. 叠加历史 `inferredParams`。
3. 规则补位：`key=value`、JSON 片段、别名、枚举、默认值、API 特定规则。
4. 固定值覆盖冲突。
5. 必填/类型校验。

合并语义（SRS FR-DATASET-007）：

| 场景 | 行为 |
|---|---|
| 有追加词（再/加/同时/并且）且无替换词 | 追加；集合字段并集 |
| 有替换词（改成/换成/修改为） | 覆盖 |
| 删除词（去掉/删除/不要）+ 参数名 | 删除该参数 |
| 合并结果为空 | 回退上一轮 |
| 参数名中英文别名 | 先归一，再合并 |

### 5.8 Prompt 预算

总预算 16,000 字符（建议按 token 近似）：

| 段 | 预算 |
|---|---|
| 用户问题 | 1,800 |
| 归一化问题 | 1,600 |
| 术语表 | 1,200 |
| 时间范围 | 500 |
| API 候选 | 1,800 |
| 路由指引 | 1,800 |
| 执行策略 | 900 |
| RAG/其他 | 剩余 |

截断优先级：先截 RAG/候选，再截术语，最后保留用户问题与执行策略。超预算记录 WARN。

---

## 6. 工具层

### 6.1 工具注册

模型可见工具：

| 工具 | 用途 | 是否受 workflowOnly 限制 |
|---|---|---|
| `listAvailableApis` | 列出可用 API | 否 |
| `searchRelevantApis` | 语义检索 API | 否 |
| `callHttpApi` | 调用 12 个下游 API | 是 |
| `retrieveKnowledgeContext` | RAG 检索 | 否 |
| `saveStdfDatasetByQuery` | 保存 STDF 数据集 | 工作流内部 |
| `generateDashboardJsonFile` | 生成看板 JSON | 工作流内部 |
| `exportDashboardPpt` | 导出 PPT（P2） | 工作流内部 |

`callHttpApi` 的 `apiName` 用 enum 限制；`narrowToolScope` 时 enum 只保留允许项。`workflowOnly` API 从 enum 中剔除；dispatcher 再做一次硬拦截，防止模型伪造。

### 6.2 工具循环

首选单次流式调用，边收边发；只有流式工具调用不可用时才降级两阶段。

```text
messages = [system, user...]
for round in range(MAX_ROUNDS=8):
    stream = llm.chat(messages, tools=allowed_tools, stream=True)
    tool_calls = []
    text_buffer = []          # 前 200 字符先缓冲，避免“已输出文本又改走工具”
    emitted = 0

    async for chunk in stream:
        if chunk.delta.content:
            text_buffer.append(chunk.delta.content)
            if emitted or sum(len(x) for x in text_buffer) >= 200:
                flush_buffer_as_delta()
                emitted += 1
        if chunk.delta.tool_calls:
            accumulate(tool_calls)

    if not tool_calls:
        flush_buffer_as_delta()
        break

    # 有工具调用：丢弃本轮缓冲文本，只发工具事件
    for call in tool_calls:
        emit tool_call
        result = dispatcher.execute(call)
        emit tool_done
        messages.append(tool_result)
else:
    emit error "工具调用轮次超限"
```

降级方案（当 DeepSeek 流式工具调用不稳定时）：

1. 非流式调用，仅用于决策是否调用工具。
2. 有工具调用：执行、回灌，再进入下一轮。
3. 无工具调用：用同一 messages 再做一次流式回答。

要求：

- 工具结果统一为文本/JSON 字符串；失败返回 `{status:"ERROR",message:...}`，不抛异常给模型。
- 每个工具调用记录：apiName、参数摘要、耗时、成功/失败、响应大小。
- 工具结果压缩后再回灌，避免上下文爆炸。
- `tool_done.result` 在 SSE 中截断 500 字符；完整结果只用于模型上下文。
- 最终回答后做工具结果对齐：不编造未返回的数据；引用筛选时若有工具调用则清空 citations。

### 6.3 下游客户端

```python
# app/tools/downstream.py（结构示意）
class DownstreamClient:
    def __init__(self):
        self.client = httpx.AsyncClient(
            base_url=settings.yms_base_url,
            timeout=httpx.Timeout(connect=3, read=10, write=10, pool=3),
            limits=httpx.Limits(max_connections=200, max_keepalive_connections=100),
        )
```

请求：

1. 从 contextvar 取 `Authorization`；缺失返回工具错误，不调用下游。
2. 注入 `X-Trace-Id`、`X-Session-Id`、`X-User-Id`、`X-Tenant-Id`。
3. 按 API 定义分类 path/query/body。
4. 固定值覆盖、默认值补空、必填/类型校验。
5. `strict=true` 时拒绝未定义参数；否则按方法放 query/body。
6. 读取响应：JSON 或二进制。

### 6.4 韧性

| 保护 | 参数 |
|---|---|
| 并发舱壁 | 120 |
| 连接超时 | 3s |
| 读超时 | 10s |
| 重试 | 2 次，指数退避 + jitter |
| 熔断 | 失败率 50%，打开 10s |
| 写接口 | 不重试 |

实现：

- `asyncio.Semaphore(120)` 做舱壁。
- 自研 `CircuitBreaker`（按 apiName 维度），状态 `CLOSED/OPEN/HALF_OPEN`。
- `tenacity.AsyncRetrying` 只包装 READ 请求；`operationType=WRITE` 或 `workflowOnly=true` 禁用重试。
- 熔断打开时快速失败，返回可读错误，由模型决定是否换接口/提示。

### 6.5 文件响应

判断：

- `Content-Type` 为 `application/octet-stream`、`application/pdf`、Excel、ZIP 等，或 `Content-Disposition: attachment`。
- 否则按文本/JSON 处理。

处理：

1. 读取 bytes；空文件报错。
2. 规范化文件名（去路径、非法字符）。
3. 调 `ExportStorage.save()` 写 MinIO；失败写本地。
4. 生成预签名 URL（24h）或本地 URL。
5. 返回 `FileResult`。

### 6.6 响应压缩

用于回灌模型的工具结果：

| 维度 | 限制 |
|---|---|
| 总字符 | 12,000 |
| 数组元素 | 20 |
| 嵌套深度 | 5 |
| 单字符串 | 600 |
| 对象关键字段 | 保留前 4 个 + 摘要 |

规则：

- 先保留业务关键字段（total、records、id、name、status）。
- 超限加 `...truncated` 标记。
- 不把压缩后的结果当成完整数据返回给用户；最终回答应说明“已截断”。

---

## 7. RAG

### 7.1 流水线

```mermaid
flowchart LR
    A[MinIO knowledge] --> B[扫描/过滤]
    B --> C[解析]
    C --> D[清洗]
    D --> E[分块]
    E --> F[Embedding 512]
    F --> G[(agent_rag_segment)]
    G --> H[向量/词法/关键词召回]
    H --> I[RRF]
    I --> J[LLM 重排]
    J --> K[上下文/引用]
```

### 7.2 扫描

- 桶 `knowledge`；前缀可配；最多 10,000 对象。
- 扩展名：`.pdf`、`.docx`、`.xlsx`、`.pptx`、`.txt`、`.md`、`.png`、`.jpg`、`.jpeg`。
- 单文件 ≤100MB；超限跳过并记录。
- `source = "<bucket>/<object_key>"`，必须稳定。
- 签名：`etag:size`（或 `last_modified`）；相同则跳过。

### 7.3 解析

| 类型 | 库 | 输出 |
|---|---|---|
| PDF | PyMuPDF | 按页文本/块 |
| DOCX | python-docx | 段落、表格 |
| XLSX | openpyxl | 工作表/行 |
| PPTX | python-pptx | 幻灯片/形状/表格 |
| TXT/MD | 内置 | 文本 |
| 图片 | pytesseract（可选） | OCR 文本 |

要求：

- 单文件解析超时 600 秒；超时跳过。
- 单文件最多 200,000 字符；超出截断。
- 解析失败记录 `source`、错误类型，不阻塞其他文件。
- `pageNo`、`blockIndex`、`locator`、`processor` 保留，供引用。

### 7.4 清洗与分块

清洗：

1. 折叠空白、去零宽字符。
2. 统计每页首/尾行，出现频率高的作为页眉页脚样板删除。
3. 删除页码/“第 X 页/共 Y 页”/版权行。
4. 计算符号比例、替换字符比例；噪声块丢弃。
5. 保留原文回溯字段。

分块：

| 类型 | 大小 | 重叠 | 规则 |
|---|---|---|---|
| 文本 | 500 | 80 | 递归分隔：段落 → 句号 → 分号 → 逗号 → 字符 |
| 表格 | 180–320 | 0 | 按行；每段保留表头 |
| 图片 | 120–260 | 0 | 短段；保留 OCR 文本 |

- 合并短段上限 520。
- 超长无标点按字符硬切。
- 质量过滤：有效字符比例过低、重复行过多丢弃。

### 7.5 向量与存储

- 模型：`BAAI/bge-small-zh-v1.5`，`normalize_embeddings=True`。
- 批次：64；CPU 线程池执行，信号量限制并发（建议 1–2）。
- 维度：512；与 `vector(512)` 一致。
- 写入：按 `source` 事务性替换；失败回滚，不留半套索引。
- 索引：ivfflat cosine；数据量起来后 `ANALYZE`；`lists` 按行数调整（建议 `sqrt(rows)`）。

### 7.6 混合召回

三路各 top50：

1. **向量**：`embedding <=> query_vec`，余弦距离；最低相似度 0.42。
2. **词法**：`pg_trgm` + 中文 2–4 字 n-gram；`content ILIKE`/`similarity`。
3. **关键词**：从查询提取词项，按命中数与位置排序。

融合：

```text
rrf(d) = Σ 1 / (k + rank_i(d)), k=60, 权重 1.0/1.0
```

后处理：

- 按 `source + chunk_index` 去重。
- 截断 20 条。
- 若向量通道全部低于阈值，保留向量 top1，避免“全空”。

### 7.7 重排

1. 启发式：关键词覆盖率、块类型、页面位置。
2. LLM：前 12 条，输出 `{items:[{id,score,confidence}]}`。
3. 融合：`rankPrior * (1 - 0.70) + llmScore * 0.70`。
4. LLM 置信度 <0.25 或解析失败：回退启发式排序。
5. 候选 <2：不调用 LLM。

### 7.8 上下文与引用

上下文：

- 取 top6；总字符 ≤4,200。
- 每段带 `source`、`blockType`、`pageNo`、`locator`、`score` 头。
- 超预算从尾部截断。

引用：

- 有工具调用 → `citations=[]`。
- 最多 3 条。
- 按 `source + chunk_index` 去重。
- 置信度低于 0.60 时按兜底条件决定是否展示。
- `preview` 截断，避免泄露整段。

### 7.9 索引生命周期

- 启动：`RAG_SYNC_ON_STARTUP=true` 时后台任务；不阻塞启动。
- 手动：`POST /rag/reindex`；`asyncio.Lock` 串行，重复请求等待或返回进行中。
- 增量：签名未变跳过；新增/变化重建；源删除则删除对应分段。
- 空源：`clear_on_empty_source=false` 保留旧索引；否则清空。
- 统计：`/rag/stats` 返回分段数；`/rag/retrieve?query=` 返回调试命中。

---

## 8. 数据集工作流

### 8.1 动作拆分

Python 正则注意：Java 的 `\p{IsHan}` 改为 `[\u4e00-\u9fff]`。

```python
HAN = r"\u4e00-\u9fff"
NAME_PATTERNS = [
    rf"(?:数据集名称|数据集名|dataset\s*name|search\s*pool\s*name|searchpoolname)"
    rf"\s*(?:是|为|叫做|叫|名叫)?\s*[:：=]?\s*(?:\"([^\"]+)\"|'([^']+)'|([^,，。；;\n\r]+))",
    rf"(?:保存|存为|存成|保存为|保存成|落库|存到)\s*(?:成|为|到)?\s*(?:数据集)?\s*([{HAN}A-Za-z0-9_\-]{{1,64}})",
    rf"(?:数据集|dataset)\s*([{HAN}A-Za-z0-9_\-]{{1,64}})",
]
```

规则：

- 名称清洗：去引号/反引号、trim；空视为未提供。
- 保存意图：命中保存词 且（有名称或出现“数据集/查询池”）。
- 看板意图：命中看板词 且 命中生成/创建/新建/做/画/导出；或命中“生成看板/创建看板/做看板”。
- 查询片段：删除名称子句、保存动作子句、看板动作子句、尾部连接词；压缩空白；为空用原消息。
- 接管条件：保存意图成立；查询片段路由到 `stdfLotInforList`，候选分 ≥ `max(0.55, 选中分-0.10)`；否则放行。

### 8.2 状态机

```text
IDLE
  → PARSE (提取名称/意图/查询)
  → NEEDS_CONFIRMATION (名称/条件缺失)
  → FETCH (全量分页)
  → SAVE (stdfFileSearchSave)
  → SUCCESS
  → ERROR (任一步失败)
```

结果：

```json
{
  "status": "SUCCESS|NEEDS_CONFIRMATION|ERROR",
  "workflowStatus": "SUCCEEDED|NEEDS_CONFIRMATION|FAILED",
  "datasetName": "A",
  "datasetId": "123",
  "recordCount": 2500,
  "message": "..."
}
```

### 8.3 全量分页

1. 去掉分页参数：`current`、`size`、`page`、`pageSize`。
2. 首页 `size=1000`，读取总数（兼容 `total`、`data.total`、`recordsTotal`）。
3. 循环：
   - 累加本页记录。
   - 达到总数 → 停止。
   - 总数未知且本页 <1000 → 停止。
   - 超过 500 页 / 50 万 → 失败。
4. 总数已知但累计不足 → 失败：“拉取不完整，请缩小范围”。
5. 单页无记录且总数为空 → `NEEDS_CONFIRMATION`，要求补充条件。
6. 按 `stdfSeq`/`id` 去重。

内存策略（已决策 D-07 O-04）：

- 只保留保存接口需要的字段（`stdfSeq` 等），不保留完整记录。
- **20 万条以下**：内存聚合后一次组装保存请求体。
- **达到 20 万条**：切换到临时 NDJSON（`${tmp}/stdf-dataset-<session>-<ts>.ndjson`），保存时流式读取并组装请求体；成功/失败都删除临时文件。
- 阈值可配：`DATASET_SPOOL_THRESHOLD=200000`。
- 失败不保存部分数据。

### 8.4 同名更新

1. `stdfFileSearchList` 按名称查询。
2. 匹配 `searchPoolName` / `datasetName` / `name`，大小写不敏感、trim。
3. 取 `id` / `searchId` / `datasetId`。
4. 多条同名：取最近更新时间最新；无法判断（时间相同/缺失）→ 报错，要求改名。
5. 保存载荷带 `id` 即更新；不带即新建。

### 8.5 幂等

签名：

```text
workflowName | sessionId | datasetName | canonical_json(queryParams)
```

- `canonical_json`：key 排序、去空白、统一类型。
- Redis key：`agent:workflow:idem:<sha256>`，TTL 2 小时。
- 流程：
  1. `GET` 命中 → 返回缓存结果。
  2. `SET NX EX 60` 拿执行锁；拿不到则轮询结果 ≤5 秒。
  3. 成功写结果 `SET EX 7200`；失败删除锁。
- 写接口不重试；幂等只防重复提交，不替代下游事务。

### 8.6 结果回写

成功：

- 写 `TaskStateStore`：`datasetId`、`datasetName`、`searchId`、查询参数。
- 写 `ChartContextStore`：最近工具调用。
- 供后续“生成看板”使用。

失败：

- 不写成功状态；保留上一轮状态，避免污染续问。

---

## 9. 看板

### 9.1 模板与 Schema

- 目录 `templates/dashboard/*.json`，23 个文件，覆盖 22 类图表。
- 启动时加载并建索引：`type -> template`；缺失类型记录 WARN，不阻塞启动。
- 模板是契约资产，字段名不得改；Python 只做深拷贝、绑定、reflow。
- 每个模板至少校验：`draggableItems`、`pageAllData`、组件 `type/id/i/x/y/w/h`、`w<=24`。

### 9.2 指令解析

输出：

```python
@dataclass
class DashboardCommand:
    operation: Literal["ADD", "REMOVE", "MODIFY", "REPLACE", "CLEAR"]
    target_types: list[str]
    all_charts: bool
    normalized_instruction: str
    scope: Literal["NEW", "CURRENT", "AUTO"]
```

规则：

- 显式 `action`/`chartTypes`/`scope` 优先。
- 关键词：加/新增/添加 → ADD；删/移除 → REMOVE；改/调整/设置 → MODIFY；替换/换成 → REPLACE；清空/全部删除 → CLEAR。
- `NEW` 且非 `CLEAR` → 按 `REPLACE` 处理。
- “生成 dashboard/json”未指定类型 → 全部图表。
- 未识别类型：保留当前图表或追问，不静默丢弃。

### 9.3 数据集解析

优先级：

1. 显式 `searchId`。
2. LLM 引用判定 ≥0.45。
3. 显式名称正则 → `stdfFileSearchList` 查。
4. 会话 `searchId`。
5. 最近工具上下文。
6. 追问（`NEEDS_CONFIRMATION`）。

规则：

- REPLACE 且无数据集 → 必须追问。
- ADD/REMOVE/CLEAR 可复用当前数据集。
- 名称查不到 → 报错并给出候选。

### 9.4 批次与测试项

1. `stdfFileSearchInfo(searchId)` → `body.details` → `lotInforIds`。
2. 测试项图表或显式提测试项：`analysisFilterTestItem(searchId, lotInforIds, size=10000)`。
3. 取 `testItemIds`、`testNames`、`testItems`；超过 10,000 分页。
4. 无 details → 失败；无测试项 → 失败提示。

### 9.5 布局与绑定

布局：

- 24 列；默认高 4。
- 深拷贝模板；按目标类型选择单图/组合。
- reflow：按 `y/x` 排序；`x+w>24` 换行；重叠则下推。
- 保持组件 `id/i` 稳定；新增生成唯一 ID。

绑定：

- 递归遍历 `draggableItems`。
- 写 `pageAllData.dataSet.searchId`、`lotInforIds`。
- 测试项图表写 `testIds`、`testItemIds`、`testNames`、`testItems`、`allTestIds`。
- 写 `pageAllData.dashboardName`、顶层 `dashboardName`。
- 重置运行时 `children`，避免残留。
- 绑定后做 schema 校验：每个图表至少有 `searchId`；测试项图表至少有 `testItemIds`。

### 9.6 参数调整

识别：

| 意图 | 字段 |
|---|---|
| 标题 | `options.title` |
| 显示/隐藏标题 | `options.showTitle` |
| 图宽/表宽 | `options.width` / `options.tableWidth` |
| 分组 | `options.groupByFields` / `formData.groupBy` |
| 分图 | `options.splitBy` / `formData.split` |

规则：

- 只改点名图表；未点名时按当前选中/全部。
- 无法识别的字段记 `unresolved`，不破坏模板。
- 有意图无指令 → 澄清。
- 不允许修改模板外的任意 JSON 路径。

### 9.7 保存/更新

流程：

1. 判断新建/更新：
   - 会话有 `dashboardId` 且 `scope != NEW` → 更新。
   - 明确“改当前/更新” → 更新。
   - 否则新建。
2. 更新前查 `sysDashboardDetail` 补齐 `exePlan`、`thumbnail`、`dashboardType`、`valid`；失败回退新建。
3. 调 `sysDashboardSave` / `sysDashboardUpdate`。
4. `layout` 以内层 JSON 字符串传入（不是对象）。
5. 解析响应：HTTP 200、业务 `code=0/200`、`data.id`/`id`。
6. 返回 `DashboardSaveResult{dashboardId,dashboardName,message}`。

写保护：

- `sysDashboardSave/Update` 标 `workflowOnly=true`、`workflowName=generateDashboardJsonFile`。
- 模型直接调用 → dispatcher 拒绝。
- 工作流内部走 `DownstreamClient`，不经过工具拦截。

### 9.8 JSON 文件与 PPT

JSON：

- 文件名：`dashboard-<session18>-<count>charts-<ts>.json`。
- 上传 `agent-export/exports/yyyyMMdd/`；失败写本地。
- 返回 `FileResult`，含 `downloadUrl`、`previewUrl`。
- 无 `dashboardId` 不生成预览 URL。
- 看板 FILE 响应在通用 `FileResult` 上增加 `sessionId`、`operation`、`dashboardSaveApi`、`dashboardName`、`dashboardId?`、`pageKey?`、`previewUrl?`、`searchId?`、`datasetName?`、`testItemIds?`、`chartCount`、`selectedCharts`、`message`，字段以 SRS FR-DASH-008 为准。

PPT（P2，决策 D-07 O-02）：

- `python-pptx`；模板存放于 MinIO `agent-export` 的 `templates/ppt/`（或本地 `assets/templates/ppt/` 兜底）；由产品提供。
- 布局：`IMAGE_9_GRID` 每页 9 图；`IMAGE_SINGLE` 每页 1 图。
- 模板缺失返回 `PPT_TEMPLATE_STORAGE_MISSING`，不重试。
- 不在 IN-01~IN-07 阻塞；IN-08 处理。

### 9.9 会话状态与待补全

- 生成成功后写：`selectedTypes`、`searchId`、`datasetName`、`dashboardId`、`layout`。
- 后续指令优先从 `layout` 推导当前图表；与 `selectedTypes` 冲突时以 `layout` 为准。
- TTL 6 小时；过期按新任务，不报错。
- 待补全任务 TTL 15 分钟；用户回复“加入当前/新建”时合并原任务。
- 存储：进程内 `TTLStore`；同一 session 加锁。

---

## 10. 导出

### 10.1 存储

统一 `ExportStorage`：

```python
async def save(
    *, file_name: str,
    content: bytes,
    content_type: str,
    api_name: str,
    session_id: str,
) -> StoredFile:
    ...
```

对象键：

```text
exports/yyyyMMdd/<api>-<ts>-<uuid8>-<file>
```

规则：

- 文件名 sanitize：去路径分隔符、`..`、控制字符；保留扩展名。
- MinIO `put_object`；失败写 `${APP_EXPORT_FALLBACK_DIR}/yyyyMMdd/`。
- 预签名 24 小时；**对外 URL 使用 `MINIO_PUBLIC_ENDPOINT`（决策 D-07 O-01）**：生产设为 `https://minio.<DOMAIN>`，经独立域名反代到 `127.0.0.1:9000`；本地/无独立域名时留空，回退 `http://127.0.0.1:9000` 并走本地下载 `/api/agent/files/local`。
- 返回 `storageType=MINIO|LOCAL`。

### 10.2 本地下载

`GET /api/agent/files/local?day=yyyyMMdd&name=<fileName>`：

1. `day` 必须 8 位数字。
2. `name` 不含 `..`、`/`、`\`。
3. `Path(day_dir, name).resolve()` 必须在 `day_dir.resolve()` 下。
4. 文件存在且是普通文件；否则 404。
5. `Content-Disposition: inline`。

### 10.3 清理

- APScheduler 每天 03:00。
- 保留 3 天；删除 MinIO `agent-export/exports/` 过期对象 + 本地过期目录。
- 单实例无需分布式锁；加 `asyncio.Lock` 防重入。
- MinIO 不可用只清本地，记录错误。
- 返回删除数量并打日志。

---

## 11. 术语

### 11.1 数据与加载

- 表：`agent_term_dictionary`、`agent_term_rule`、`agent_term_correction_log`。
- 启动加载 `terms/*.json`、`terms/rules/*.json`：
  - 术语 upsert `PRESET/0.85`。
  - 规则 upsert + 编译；非法正则记录 WARN，继续。
  - 失败不阻塞启动。

### 11.2 归一

见 5.2。补充：

- Python `re` 与 Java 正则差异：`\p{IsHan}` 改 `[\u4e00-\u9fff]`；命名组语法检查。
- 中文边界：避免把“良率”中的“率”替换成其他词。
- 替换后重新压缩空白，但不改变原意。
- 术语表格式：`别名 => 标准词：描述`，最多 12 条/1,200 字符。

### 11.3 学习

- 入口 `POST /terms/learn?message=...`。
- 规则抽取：`改成`、`指的是`、`以后叫做` 等。
- 去重、去自映射；最多 2 条/消息。
- 写 `USER_CORRECTION/0.95` + 日志 + 缓存。
- 不接主链路，避免“聊天中自动改词”不可控。

### 11.4 手工维护

- `POST /terms/upsert`：alias/canonical ≤128，description ≤512。
- `POST /terms/batch-upsert`：空项跳过，返回 updated/activeTerms。
- 写 `MANUAL/0.99`；刷新缓存。
- 校验失败 400 `VALIDATION_ERROR`。

### 11.5 缓存与热加载

- 本地 `cachetools.TTLCache` 30 分钟；Redis 12 小时。
- Key：`agent:term:alias:<alias>`；值 JSON。
- 未命中短 TTL 5 分钟，防穿透。
- `reload` 原子替换术语/规则；失败保留旧配置。
- 统计端点返回 active 数量。

---

## 12. 运维与可观测

### 12.1 日志

字段：

```text
timestamp level traceId sessionId userId tenantId method path status durationMs event tool apiName errorCode
```

规则：

- 不打印 `Authorization`、密码、Token、完整业务数据。
- 慢请求 >1,000ms WARN。
- 工具调用 INFO：apiName、耗时、成功/失败、响应大小。
- LLM 调用 INFO：用途、耗时、token 数（如可得）、是否回退；不打印完整 Prompt/答案。
- 日志输出到 stdout，systemd/journald 收集；本地开发彩色可选。

### 12.2 指标（P2）

建议预留：

- `chat_requests_total{route,status}`
- `chat_first_token_seconds`
- `tool_calls_total{api,status}`
- `llm_calls_total{purpose,status}`
- `rag_retrieval_hits`
- `export_files_total{storage}`

### 12.3 优雅停机

1. 收到 SIGTERM：停止接收新请求。
2. 等待在途请求 ≤20 秒。
3. 取消后台任务（RAG 索引、调度器）。
4. 关闭 httpx、DB、Redis、MinIO 客户端。
5. 超时强制退出。
6. systemd `TimeoutStopSec=30`。

### 12.4 调度

- `AsyncIOScheduler`：导出清理每天 03:00；状态清理每分钟。
- 单实例运行；多实例需 Redis 锁。
- 任务异常记录日志，不使调度器退出。

### 12.5 安全边界

- 应用只监听 `127.0.0.1:18080`。
- Nginx 443 反代；办公网/VPN 白名单；管理端点仅管理员网段。
- 无应用鉴权；不实现登录/权限。
- `workflowOnly` 硬拦截。
- 本地文件路径穿越校验。
- SQL 全部参数化；动态排序字段白名单。
- 不允许模型指定任意 URL；只能调用 API 目录内接口。
- 调试页 `APP_ENV=prod` 关闭。
- CORS 默认关闭；如前端跨域，显式配置 origin，不用 `*`。

---

## 13. 数据模型

### 13.1 PostgreSQL DDL（基线）

```sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS agent_rag_segment (
    id            BIGSERIAL PRIMARY KEY,
    source        TEXT NOT NULL,
    chunk_index   INTEGER NOT NULL,
    block_type    TEXT NOT NULL,
    page_no       INTEGER,
    block_index   INTEGER,
    locator       TEXT,
    processor     TEXT,
    content       TEXT NOT NULL,
    embedding     vector(512) NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_rag_source
    ON agent_rag_segment (source);
CREATE INDEX IF NOT EXISTS idx_rag_block_type
    ON agent_rag_segment (block_type);
CREATE INDEX IF NOT EXISTS idx_rag_embedding
    ON agent_rag_segment USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);
CREATE INDEX IF NOT EXISTS idx_rag_content_trgm
    ON agent_rag_segment USING gin (content gin_trgm_ops);

CREATE TABLE IF NOT EXISTS agent_rag_meta (
    table_name  TEXT NOT NULL,
    meta_key    TEXT NOT NULL,
    meta_value  TEXT,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (table_name, meta_key)
);

CREATE TABLE IF NOT EXISTS agent_term_dictionary (
    id          BIGSERIAL PRIMARY KEY,
    alias       TEXT NOT NULL UNIQUE,
    canonical   TEXT NOT NULL,
    description TEXT,
    source_type TEXT NOT NULL DEFAULT 'PRESET',
    confidence  DOUBLE PRECISION NOT NULL DEFAULT 0.85,
    hit_count   BIGINT NOT NULL DEFAULT 0,
    active      BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_term_canonical
    ON agent_term_dictionary (canonical);
CREATE INDEX IF NOT EXISTS idx_term_active
    ON agent_term_dictionary (active);

CREATE TABLE IF NOT EXISTS agent_term_correction_log (
    id          BIGSERIAL PRIMARY KEY,
    session_id  TEXT,
    alias       TEXT NOT NULL,
    canonical   TEXT NOT NULL,
    message     TEXT,
    strategy    TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_term_log_session
    ON agent_term_correction_log (session_id);

CREATE TABLE IF NOT EXISTS agent_term_rule (
    id          BIGSERIAL PRIMARY KEY,
    rule_name   TEXT NOT NULL UNIQUE,
    strategy    TEXT NOT NULL,
    expression  TEXT NOT NULL,
    priority    INTEGER NOT NULL DEFAULT 0,
    enabled     BOOLEAN NOT NULL DEFAULT TRUE,
    description TEXT,
    source_type TEXT NOT NULL DEFAULT 'PRESET'
);
```

说明：

- 表名、字段名与 SRS 3.7 对齐；不要改成 Python 风格。
- `ivfflat` 在空表上创建可接受，但数据量起来后应 `ANALYZE` 并重建索引。
- 中文词法通道不依赖 `zhparser`；用 `pg_trgm` + 中文 2–4 字 n-gram（决策 D-07 O-03）。若现场安装 `zhparser`，可额外建 `to_tsvector('chinese', content)` 的 GIN 索引并切换查询，不影响表结构。首版 SQL 查询统一走 `pg_trgm`，不要求 `zhparser` 安装。
- 迁移用 Alembic；启动时不自动 `create_all`，避免生产误建表。

### 13.2 Redis Key

| Key | 值 | TTL |
|---|---|---|
| `agent:chat:memory:<sessionId>` | 消息 JSON | 7 天（保留契约；本轮清空） |
| `agent:term:alias:<alias>` | 术语 JSON | 12 小时 |
| `agent:workflow:idem:<sha256>` | 保存结果 JSON | 2 小时 |
| `agent:lock:session:<sessionId>` | 锁标记 | 30 秒 |
| `agent:lock:rag:reindex` | 锁标记 | 10 分钟 |

### 13.3 进程内状态

| Store | Key | TTL | 上限 |
|---|---|---|---|
| `TaskStateStore` | sessionId | 6h | 10,000 |
| `ChartContextStore` | sessionId | 6h | 10,000 |
| `SessionDashboardStateStore` | sessionId | 6h | 10,000 |
| `PendingDashboardTaskStore` | sessionId | 15m | 10,000 |

实现：

- `TTLStore` 带 `asyncio.Lock`；每 60 秒清理；超限淘汰最旧。
- 值用 dataclass/Pydantic，避免裸 dict 漂移。
- 跨进程不共享；部署必须单实例。

### 13.4 MinIO

| 桶 | 前缀 | 内容 |
|---|---|---|
| `knowledge` | — | PDF/DOCX/XLSX/PPTX/TXT/MD/图片 |
| `agent-export` | `exports/yyyyMMdd/` | Excel、看板 JSON、PPT、其他文件 |

本地兜底：`${APP_EXPORT_FALLBACK_DIR}/yyyyMMdd/`。

---

## 14. 非功能设计

### 14.1 性能

| 项 | 目标 | 实现 |
|---|---|---|
| 首字 P95 | <5s | 并行准备；先发 `status`；流式工具调用；前 200 字符缓冲 |
| 端到端 | 下游 10s、模型 60s | 总超时 300s（流式）/120s（detail） |
| 并发 | 参考 300 | Uvicorn 单进程 + asyncio；stream 信号量 32 |
| 下游舱壁 | 120 | `asyncio.Semaphore(120)` |
| 数据集 | 50 万条 | 分页 + 仅保留必要字段；超阈值落临时文件 |
| RAG | 1 万对象 | 后台索引；分批；单文件超时 |

优化点：

- 术语/API 目录/模板启动加载到内存。
- RAG 查询并行三路，不串行。
- LLM 重排只取前 12；无候选不调用。
- 工具结果压缩后再回灌，减少 token。

### 14.2 并发与隔离

- 同一 session 写操作串行；不同 session 并行。
- `stream` 信号量 32，`prepare` 信号量 48；满时排队，超时返回 503/500。
- Embedding 线程池 2；解析线程池 2；避免 CPU 打满事件循环。
- 下游调用全部 async；禁止在事件循环中做同步 IO。

### 14.3 降级矩阵

| 依赖 | 故障表现 | 降级 |
|---|---|---|
| DeepSeek | 超时/5xx | 规则兜底；确定性短路仍可用；通用链路返回错误 |
| RAG | 不可用/无命中 | 不阻塞工具；citations 为空 |
| PostgreSQL | 不可用 | RAG/术语不可用；健康 DOWN；查询工具仍可用 |
| Redis | 不可用 | 术语回源 DB；幂等退化为进程内；对话继续 |
| MinIO | 不可用 | 导出写本地；RAG 无源；启动不阻塞 |
| 下游 YMS | 超时/5xx | 工具错误；模型提示；不编造数据 |

### 14.4 安全

- 无应用鉴权；部署边界是唯一控制。
- 管理端点仅管理员网段。
- `workflowOnly` 硬拦截。
- 路径穿越防护。
- SQL 参数化；白名单排序字段。
- 日志脱敏。
- 不返回内部路由字段、Prompt、堆栈。
- 证书私钥权限 600；配置文件 640。

### 14.5 可维护性

- Prompt 外置、版本化；启动校验 9 个文件。
- API 目录/术语/规则/看板模板热加载。
- 业务阈值集中 `constants.py`，不散落。
- 每个模块有明确输入/输出 dataclass。
- 契约测试覆盖 16 端点 + 8 SSE + 10 错误码。

---

## 15. 测试策略

### 15.1 分层

| 层级 | 工具 | 内容 |
|---|---|---|
| 单元 | pytest | 参数校验、动作拆分、分块、RRF、门控公式、术语匹配、路径校验 |
| 契约 | pytest + httpx ASGITransport | 16 端点、DTO、错误码、SSE 事件 |
| 集成 | docker compose + respx | PG/Redis/MinIO/下游 mock |
| 回归 | 固定问法集 | 路由、续问、数据集、看板、RAG、术语 |
| 故障注入 | mock 环境变量 | 超时、500、熔断、空文件、MinIO 不可用 |
| 性能 | locust/k6（可选） | 首字、并发、50 万条、1 万对象 |
| 安全 | 手工 + 单测 | 路径穿越、未授权、日志脱敏 |

### 15.2 契约测试

- 16 个端点：路径、方法、状态码、字段名、字段类型。
- 8 类 SSE：事件名、payload、顺序（`tool_call` 在 `tool_done` 前）。
- 10 个错误码：触发条件与结构。
- 12 个下游 API：参数位置、固定值、必填、`workflowOnly`、文件响应。
- Dashboard JSON：外层/内层字段、24 列、绑定字段。

### 15.3 回归集

| 用例集 | 数量 | 说明 |
|---|---|---|
| 路由 | 12 API × 3 问法 | 选中正确 API |
| 续问 | 5 类短句 × 3 轮 | 参数继承/覆盖 |
| 数据集 | 10 | 新建/更新/幂等/失败 |
| 看板 | 22 类 × 1 | 模板/绑定/保存 |
| RAG | 20 问 + 引用 | 命中/无命中/有工具 |
| 术语 | 10 别名 | 最长匹配/替换 |
| 导出 | 6 | Excel/JSON/本地/清理 |

LLM 相关回归：

- 固定 Prompt + temperature 0，但模型仍可能漂移；用“结构断言”而非逐字比对。
- 记录实际输出作为基线，变更 Prompt/模型时人工评审。
- 关键规则（门控、参数）用单元测试覆盖，不依赖 LLM。

### 15.4 故障注入

| 场景 | 方法 | 预期 |
|---|---|---|
| 下游 500 | `MOCK_FAIL_MODE=500` | 工具错误，不崩溃 |
| 下游超时 | `MOCK_FAIL_MODE=timeout` | 熔断/超时错误 |
| 下游慢 | `MOCK_DELAY_MS=800` | 重试/降级 |
| MinIO 不可用 | 停容器 | 导出 LOCAL |
| Redis 不可用 | 停容器 | 术语回源/继续 |
| PG 不可用 | 停容器 | 健康 DOWN；RAG/术语降级 |
| 模型超时 | 代理延迟 | 规则兜底/错误 |
| 空文件 | mock 返回 0 字节 | 明确错误 |
| 模板缺失 | 删模板 | 启动 WARN；对应类型追问 |

### 15.5 人工验证机制

每轮代码实现后，产出 `2155/dev/iterations/IN-xx-verify.md`，包含：

1. 前置条件（依赖、配置、数据）。
2. 启动/重启命令。
3. 用例表：编号、操作、预期、实际、结论。
4. 证据：curl 输出、SSE 片段、日志、截图。
5. 失败回传模板：用例编号 + 实际输出 + 日志 traceId。

验证通过标准：

- 本轮 P0 用例全部通过。
- 上轮核心用例无回归。
- 无未处理 500；已知问题记录在案。

---

## 16. 迭代计划

> 代码实现与人工验证交替。每轮结束必须能演示一条完整链路。

### IN-01 工程骨架与契约层

**范围**：项目初始化、配置、日志、Trace、健康、统一错误、SSE 编码、空编排。

**交付**：

- `app/main.py`、`core/config.py`、`core/logging.py`、`core/context.py`、`api/errors.py`、`api/routers/health.py`。
- `/actuator/health`、`/health`、16 个端点占位（未实现返回明确错误）。
- SSE 空跑：`status/session/done`。
- `tests/contract/test_health.py`、`test_errors.py`。

**人工验证**：

- 启动服务，健康 200。
- 空消息 400；超长 400；非法 JSON 400。
- SSE 事件格式正确。
- 响应头有 `X-Trace-Id`。

### IN-02 对话主链路

**范围**：DeepSeek 客户端、工具循环骨架、Redis 记忆、流式回答、同步详情。

**交付**：

- `llm/client.py`、`llm/tool_loop.py`、`chat/orchestration.py`、`chat/detail.py`。
- `/chat/stream`、`/chat/detail` 可用。
- 无工具时正常回答；工具调用先打通 `listAvailableApis`。

**人工验证**：

- “你好”流式输出，`done` 含 answer。
- `/chat/detail` 返回结构完整。
- 模型超时/401 时错误可读。
- 同一 session 两轮不串状态。

### IN-03 路由与实时查询

**范围**：术语、API 目录、召回/重排/融合、门控、参数抽取、12 个下游工具、文件响应。

**交付**：

- `routing/*`、`tools/*`、`term/*`（基础）。
- 12 个 API JSON 加载；`callHttpApi` 可用。
- `workflowOnly` 拦截。
- 文件导出基础。

**人工验证**：

- “查 N20L28 的 STDF 数量” → `stdfLotInforList`。
- “导出良率 Excel” → `yieldExport`，返回 FILE。
- 缺 `binType` → 参数错误。
- 模型直接调 `sysDashboardSave` → 拒绝。
- 术语“机台”归一。

### IN-04 RAG

**范围**：索引、解析、分块、Embedding、召回、重排、引用。

**交付**：

- `rag/*`、`storage/db.py` 向量仓储。
- `/rag/reindex`、`/rag/stats`、`/rag/retrieve`。
- 启动索引。

**人工验证**：

- 上传 2 个文档到 `knowledge`，reindex 后 segments >0。
- “良率为什么下降”返回引用；有工具调用时 citations 为空。
- MinIO 停掉，服务仍可启动。

### IN-05 数据集工作流

**范围**：动作拆分、续问保存、单轮查询+保存、同名更新、全量分页、幂等。

**交付**：

- `dataset/*`、`chat/follow_up.py`、`chat/single_turn_stdf.py`。
- 结果契约。

**人工验证**：

- “查 N20L28 保存成 A” → SUCCESS。
- 再次保存同名 → 更新。
- 2 小时内重复 → 缓存。
- 模拟 2500 条 → 3 页拉全。
- 模拟缺总数且拉不全 → 失败。

### IN-06 看板

**范围**：指令解析、数据集/批次/测试项、模板、布局、绑定、参数、保存/更新、JSON 文件、会话状态。

**交付**：

- `dashboard/*`、模板加载、`generateDashboardJsonFile`。
- 22 类模板验证。

**人工验证**：

- “生成良率箱线图看板” → 保存成功 + JSON 下载。
- “加一个直方图” → 当前看板追加。
- “清空看板” → CLEAR。
- 测试项图表绑定 `testItemIds`。
- 模型直接调 save/update → 拒绝。

### IN-07 导出、术语维护、运维

**范围**：导出清理、术语学习/手工/规则/热加载、API 热加载、调试页、优雅停机。

**交付**：

- `export/cleanup.py`、`term/*` 完整、`/apis/reload`、`/terms/*`。
- APScheduler。

**人工验证**：

- 导出文件 3 天后清理（可用短 TTL 测试）。
- 术语学习“以后把 yield 叫做良率” → 1 条。
- reload 后 activeTerms 增加。
- 非法正则不影响其他规则。
- 停机 20 秒内完成。

### IN-08 PPT、回归、性能、上线检查

**范围**：PPT（P2）、全量回归、故障注入、性能、部署验收。

**交付**：

- `dashboard/ppt.py`（如模板就绪）。
- 回归报告、性能报告、上线检查表。

**人工验证**：

- PPT 九宫格/单图（模板可用时）。
- 22 类看板回归。
- 故障注入矩阵。
- Nginx SSE 不缓冲。
- 端口不对公网开放。

---

## 17. 风险与决策（2026-12-23 评审定稿）

### 17.1 风险

| 风险 | 影响 | 缓解 |
|---|---|---|
| SSE 被缓冲 | 前端收不到中间事件 | `proxy_buffering off`、逐条 flush、`X-Accel-Buffering: no` |
| LLM JSON 不稳定 | 路由/重排失败 | JSON 修复 + 硬规则兜底 + 结构断言 |
| 中文词法召回弱 | RAG 关键词命中低 | pg_trgm + 中文 2–4 字 n-gram；回归集 |
| 50 万数据集内存 | OOM/超时 | 只存必要字段；20 万条以上落临时 NDJSON，分批 |
| 看板模板字段多 | 绑定遗漏 | schema 校验 + 22 类回归 |
| 预签名 URL 不可达 | 用户下载失败 | `MINIO_PUBLIC_ENDPOINT` 独立域名；回退本地下载 |
| 无鉴权 | 任意调用 | 回环 + Nginx + 安全组；管理端点限管理员 |
| 单实例状态 | 重启丢状态 | 可接受；关键结果落 Redis/下游 |
| Java 行为缺失 | 无法黑盒对比 | 以 SRS 为准；动作拆分规则自测 |
| 模型/Prompt 漂移 | 行为变化 | Prompt 版本化；固定回归集 |

### 17.2 决策项（已决策，D-07）

| 编号 | 问题 | 决策 | 执行要求 | 影响迭代 |
|---|---|---|---|---|
| O-01 | MinIO 预签名 URL 对外方式 | **独立域名 `https://minio.<DOMAIN>`** 反代到 `127.0.0.1:9000`；`MINIO_PUBLIC_ENDPOINT` 配置该地址；无域名环境回退本地下载 | Nginx 增加 `minio.<DOMAIN>` server 块；证书 SAN 包含该域名；安全组 443 放通办公网/VPN；本地 `.env` 留空走 `/api/agent/files/local` | IN-06 前 |
| O-02 | PPT 模板资产 | **P2 保留，模板按 MinIO `agent-export/templates/ppt/`（或本地 `assets/templates/ppt/`）交付**；缺失返回 `PPT_TEMPLATE_STORAGE_MISSING`，不阻断 IN-01~IN-07 | IN-08 前向产品确认模板文件；未到位则 IN-08 只做接口与错误处理 | IN-08 |
| O-03 | 中文词法通道 | **Phase 1 用 `pg_trgm` + 中文 2–4 字 n-gram**；不要求 `zhparser`；保留后续切换 | DDL 只建 `pg_trgm` 索引；查询不依赖 `to_tsvector('chinese', ...)`；回归集覆盖中文关键词命中 | IN-04 |
| O-04 | 50 万数据集内存策略 | **20 万条以下内存聚合；达到 20 万条切换临时 NDJSON 流式组装**；阈值可配 | `DATASET_SPOOL_THRESHOLD=200000`；临时文件成功/失败都清理；失败不保存部分数据 | IN-05 |
| O-05 | 真实域名/证书/CIDR | **按 `network-isolation-plan.md` 已填默认值执行**：应用/数据 `10.11.1.15`、管理员 `10.11.1.0/24`、办公网 `192.168.0.0/24`、VPN `192.168.2.0/24`、域名 `yms-agent.internal`、证书 `/etc/nginx/certs/yms-agent.crt|.key` | 上线前运维按现场替换为正式值；代码不硬编码，全部走环境变量 | 部署前 |
| O-06 | 旧前端 SSE 严格程度 | **严格按 SRS 8 类事件；禁止心跳/注释行**；`error` 后不发 `done` | SSE 编码器只输出 `event:`/`data:`；Nginx `proxy_read_timeout 600s` 覆盖静默；`thinking`/`tool_call` 自然保活 | IN-01 |

---

## 18. 附录

### 18.1 模块 → FR 映射

| 模块 | FR |
|---|---|
| 对话/会话 | CHAT-001~008 |
| 路由 | ROUTE-001~013 |
| 查询 | QUERY-001~009 |
| RAG | RAG-001~011 |
| 数据集 | DATASET-001~008 |
| 看板 | DASH-001~011 |
| 导出 | EXPORT-001~006 |
| 术语 | TERM-001~007 |
| 运维 | OPS-001~007 |

### 18.2 Prompt 资产

| 文件 | 用途 | 输出 |
|---|---|---|
| `agent-system.txt` | 主系统提示词 | 文本/工具调用 |
| `api-routing-rerank-system.txt` | API 候选重排 | `{items:[{apiName,score,confidence}]}` |
| `chat-route-inference-system.txt` | 路由复核 | `{route,confidence,toolScope,reason}` |
| `dashboard-dataset-reference-inference-system.txt` | 看板数据集引用 | `{referenceType,searchId,datasetName,confidence}` |
| `dashboard-intent-inference-system.txt` | 看板意图 | `{dashboardIntent,confidence,reason}` |
| `follow-up-intent-inference-system.txt` | 续问意图 | `{action,confidence,reusePreviousTask,reason}` |
| `parameter-extraction-system.txt` | 参数抽取 | JSON 参数对象 |
| `rag-rerank-system.txt` | RAG 重排 | `{items:[{id,score,confidence}]}` |
| `time-range-inference-system.txt` | 时间范围 | `{startTime,endTime,confidence}` |

规则：

- 文件头写版本号/变更日期/输出 Schema。
- 加载时校验存在；缺失启动失败。
- 输出解析失败走规则兜底，不把原始输出透给用户。

### 18.3 API 定义示例

```json
{
  "name": "stdfLotInforList",
  "description": "查询 STDF 批次信息列表",
  "method": "POST",
  "path": "/yms/stdf/stdfLotInfor/list",
  "operationType": "READ",
  "workflowOnly": false,
  "responseType": "JSON",
  "params": [
    {"name": "current", "in": "body", "type": "int", "required": false, "default": 1},
    {"name": "size", "in": "body", "type": "int", "required": false, "default": 10},
    {"name": "lotId", "in": "body", "type": "string", "required": false, "aliases": ["批次号", "批次"]},
    {"name": "waferId", "in": "body", "type": "string", "required": false, "aliases": ["晶圆号", "晶圆"]}
  ],
  "paramAliases": {"批次号": "lotId", "晶圆号": "waferId"}
}
```

```json
{
  "name": "sysDashboardSave",
  "description": "保存看板（仅工作流内部）",
  "method": "POST",
  "path": "/yms/sys/dashboard/save",
  "operationType": "WRITE",
  "workflowOnly": true,
  "workflowName": "generateDashboardJsonFile",
  "responseType": "JSON",
  "params": [
    {"name": "dashboardName", "in": "body", "type": "string", "required": true},
    {"name": "layout", "in": "body", "type": "string", "required": true}
  ]
}
```

### 18.4 Dashboard JSON 示意

```json
{
  "dashboardName": "良率看板",
  "dashboardType": "YIELD",
  "valid": true,
  "layout": "{\"draggableItems\":[{\"type\":\"yieldBoxPlotChart\",\"id\":\"c1\",\"i\":\"c1\",\"x\":0,\"y\":0,\"w\":12,\"h\":4,\"options\":{},\"formData\":{},\"dataConfig\":{}}],\"pageAllData\":{\"dashboardName\":\"良率看板\",\"dataSet\":{\"searchId\":\"9001\",\"lotInforIds\":[1,2,3],\"testItemIds\":[],\"testNames\":[],\"testItems\":[],\"allTestIds\":[]}}}"
}
```

> 字段以现有模板为准；上例只用于说明“外层 layout 是字符串、内层是对象”。

### 18.5 代码评审检查表

- [ ] 对外字段名/大小写与 SRS 一致。
- [ ] 新增端点是否在 16 个契约内；如新增，是否评审。
- [ ] SSE 事件是否逐条 flush；异常是否发 `error`。
- [ ] 下游写接口是否禁用重试；`workflowOnly` 是否硬拦截。
- [ ] 日志是否含凭证/完整业务数据。
- [ ] 本地文件路径是否 `resolve()` 校验。
- [ ] 状态是否带 TTL；是否单实例假设。
- [ ] LLM 输出是否有 JSON 容错 + 规则兜底。
- [ ] 新增配置是否有默认值/启动校验。
- [ ] 是否有对应单测/契约测试。

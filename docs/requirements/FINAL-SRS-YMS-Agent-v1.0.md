# YMS Agent 软件需求规格说明书（开发版）

> **文档编号**：SRS-YMS-2026-001
> **版本**：v1.0（开发基线）
> **保密等级**：一般
> **作者**：杨秀全
> **日期**：2026-12-23
> **代码基线**：`1bb79af1f4833aefba18a8cc572187b8a8b9d403`（`2155/dev`）
> **目标实现**：Python
> **文档状态**：开发基线（Development Baseline）

---

## 0. 文档控制

### 0.1 文档定位

本文档是 YMS Agent Python 重构的**唯一开发基线**。此前的 PRD、附录、分析文档、外部动作单均作为证据或过程材料；若与本文档冲突，以本文档为准。

本文档已固化以下内容：

- 81 条功能需求（FR）与 104 条业务规则（BR）；
- HTTP / SSE / 错误 / 下游 API / Dashboard JSON / 存储契约；
- 缺失实现的替代规则（动作拆分、PPT 导出）；
- P0/P1/P2 交付范围与验收标准；
- Python 实现要点与数据迁移策略。

### 0.2 开发就绪声明

1. 所有此前的“待确认”项已按 2026-12-23 决策固化，不再作为开发阻塞。
2. `application/ppt` 包与 `StdfDatasetOperationIntentAnalyzer` 缺失：本文档直接给出替代规则，Python 团队不需要旧实现。
3. 旧系统不可运行：验收以本文档的契约测试与行为用例为准，不依赖旧系统黑盒对比。
4. 真实下游环境未就绪：开发阶段使用 `2155/test-env/` 的本地 mock；真实联调另行安排，不影响编码。
5. 当前无鉴权：部署必须采用“本机回环 + 反向代理 + 网络白名单”；这是部署约束，不是应用代码需求。

### 0.3 需求标记

| 标记 | 含义 |
|---|---|
| `[已实现]` | 旧系统已有可运行实现 |
| `[部分实现]` | 旧系统有代码但被关闭/缺失/仅覆盖部分分支 |
| `[缺失]` | 旧系统无实现，本文档给出目标行为 |
| `[必须保持]` | Python 版必须兼容的对外契约 |
| `[建议保持]` | 用户可感知行为，应尽量等价 |
| `[可重新设计]` | 内部实现，可自由选择方案 |

### 0.4 优先级

| 级别 | 含义 |
|---|---|
| P0 | MVP 必须交付；缺少则核心闭环不成立 |
| P1 | 完整产品能力；MVP 后交付 |
| P2 | 增强能力；需求不明确或成本较高，可延后 |

---

# 1. 产品概述

## 1.1 产品定位

YMS Agent 是面向半导体芯片测试（STDF）数据分析与良率管理的**企业级自然语言操作台**。用户用自然语言完成：

1. 查询 STDF 文件、良率、测试项、机台等实时业务数据；
2. 基于企业知识库解释原理、流程、异常原因；
3. 把查询结果保存为数据集；
4. 用模板生成/修改看板 JSON；
5. 导出 Excel / JSON / PPT；
6. 维护业务术语。

设计原则：

- **确定性工作流优先**：能写死的流程不交给模型；
- **模型只做模糊判断**：意图分类、参数抽取、候选重排、回答生成；
- **契约与实现分离**：HTTP/SSE/JSON/Schema 是契约，框架可替换；
- **可降级、可追溯**：失败有明确追问或错误，不静默编造。

## 1.2 目标用户

| 角色 | 核心任务 |
|---|---|
| 芯片测试人员 | 查 STDF 文件、批次、晶圆、测试项 |
| 良率管理工程师 | 看良率趋势、分布、异常 |
| 工艺分析人员 | 分析测试项分布、过程异常 |
| 设备管理人员 | 看机台产出、利用率、测试效率 |
| 数据分析人员 | 沉淀数据集、生成看板、导出报告 |

## 1.3 核心流程

```text
用户消息
  ├─ ① 续问工作流：复用上一轮任务/参数（如“保存上面的结果”）
  ├─ ② 单轮 STDF 工作流：查询 + 保存数据集 + 可选看板
  ├─ ③ 看板直出：模板拼装看板 JSON
  └─ ④ 通用链路：术语 → RAG → 时间 → API 路由 → 决策 → 模型 → 后处理
```

优先级固定为 ①→②→③→④；任一短路命中，不再进入后续链路。

## 1.4 范围

**In Scope**：对话、路由、实时查询、RAG、数据集、看板、导出、术语、运维。

**Out of Scope**：

| 项 | 说明 |
|---|---|
| 前端页面 | 只做后端服务；`agent-lab.html` 仅调试 |
| 登录/权限体系 | 本期不做；部署层网络隔离 |
| 多租户隔离 | 仅透传 `X-Tenant-Id` |
| 数据迁移 | 不迁移现有数据；RAG 索引重建 |
| 模型训练 | 只调用现成模型 |
| 下游 YMS 改造 | 只按现有 12 个接口调用 |

## 1.5 关键假设

| 编号 | 假设 |
|---|---|
| A-01 | 保持 HTTP/SSE 契约兼容 |
| A-02 | 现有数据无需迁移；RAG 索引重建 |
| A-03 | 单实例部署；会话状态可用进程内存储 |
| A-04 | 无网关鉴权、无本地鉴权；依赖网络隔离 |
| A-05 | 沿用 DeepSeek `deepseek-chat` 与 `bge-small-zh-v1.5`（512 维） |
| A-06 | 数据集同名自动更新 |
| A-07 | 写接口不自动重试 |
| A-08 | 动作拆分规则由本文档定义（旧实现缺失） |
| A-09 | PPT 导出为 P2，按本文档目标行为实现 |

---

# 2. 系统架构与运行边界

## 2.1 系统上下文

```mermaid
flowchart LR
    FE[前端/业务系统] -->|HTTP + SSE| AG[YMS Agent]
    AG -->|OpenAI 兼容| LLM[DeepSeek]
    AG -->|HTTP| YMS[YMS 下游]
    AG -->|SQL/pgvector| PG[(PostgreSQL)]
    AG -->|KV| RD[(Redis)]
    AG -->|S3| MO[(MinIO)]
    OPS[运维] -->|健康/热加载/重建索引| AG
```

## 2.2 组件

| 组件 | 职责 |
|---|---|
| API 层 | 路由、DTO、SSE、错误、TraceId |
| 对话编排 | 短路、通用链路、后处理 |
| 路由与参数 | 术语、RAG、时间、API 召回/重排、门控 |
| 工具执行 | 下游 API、文件、看板、数据集 |
| RAG | 解析、分块、向量、召回、重排、引用 |
| 数据集 | 查询、全量拉取、保存/更新、幂等 |
| 看板 | 意图、模板、绑定、参数、保存/更新 |
| 术语 | 归一、学习、规则、缓存 |
| 存储 | PostgreSQL、Redis、MinIO、进程内状态 |

## 2.3 部署边界

```text
办公网/VPN → Nginx 443 → 127.0.0.1:18080 → Python 服务
```

- 服务只监听 `127.0.0.1:18080`；
- 无应用鉴权；Nginx/网络白名单是唯一控制；
- 单实例；进程内状态；
- 数据层只允许应用主机访问。

## 2.4 外部依赖

| 依赖 | 用途 | 失败影响 |
|---|---|---|
| YMS 12 接口 | 业务数据 | 查询/保存/看板不可用 |
| DeepSeek | 意图/抽取/重排/回答 | 质量下降，部分流程不可用 |
| PostgreSQL+pgvector | RAG/术语 | RAG/术语不可用 |
| Redis | 对话记忆/术语缓存 | 性能下降，可回源 |
| MinIO | 知识库/导出 | RAG 无源、文件回退本地 |

## 2.5 会话与状态

| 状态 | 存储 | TTL | 说明 |
|---|---|---|---|
| 对话记忆 | Redis | 7 天；窗口 40 | 每轮清空 |
| 任务状态 | 进程内 | 6 小时 | 续问 |
| 图表上下文 | 进程内 | 6 小时 | 最近工具调用 |
| 看板状态 | 进程内 | 6 小时 | 当前看板/数据集 |
| 待补全任务 | 进程内 | 15 分钟 | 看板澄清 |
| 幂等操作 | 进程内 | 2 小时 | 数据集保存 |

> 多实例部署时，必须把进程内状态迁到 Redis；本期单实例。

---

# 3. 全局契约

## 3.1 对外端点（16 个）

| 方法 | 路径 | 用途 |
|---|---|---|
| POST | `/api/agent/chat/stream` | 流式对话（SSE） |
| POST | `/api/agent/chat/detail` | 同步详情（含引用） |
| POST | `/api/agent/rag/reindex` | 重建索引 |
| GET | `/api/agent/rag/stats` | 分段统计 |
| GET | `/api/agent/rag/retrieve` | 调试检索 |
| POST | `/api/agent/apis/reload` | 重载 API 目录 |
| GET | `/api/agent/apis/stats` | API 统计 |
| POST | `/api/agent/terms/reload` | 重载术语+规则 |
| GET | `/api/agent/terms/stats` | 术语统计 |
| POST | `/api/agent/terms/rules/reload` | 重载规则 |
| GET | `/api/agent/terms/rules/stats` | 规则统计 |
| POST | `/api/agent/terms/upsert` | 新增/更新术语 |
| GET | `/api/agent/terms/enrich` | 术语归一调试 |
| POST | `/api/agent/terms/learn` | 对话学习 |
| POST | `/api/agent/terms/batch-upsert` | 批量术语 |
| GET | `/api/agent/files/local` | 本地文件下载 |

## 3.2 DTO

### ChatRequest

```json
{
  "sessionId": "optional, <=64 chars",
  "message": "required, 1..4000 chars"
}
```

### ChatDetailResult

```json
{
  "sessionId": "string",
  "answer": "string",
  "termHit": true,
  "termHitCount": 0,
  "ragHitCount": 0,
  "citations": []
}
```

### ChatCitation

```json
{
  "source": "bucket/object",
  "documentName": "文件名",
  "blockType": "TEXT|TABLE|IMAGE",
  "pageNo": 1,
  "chunkIndex": 0,
  "blockIndex": 0,
  "locator": "page:1,block:0",
  "position": "",
  "processor": "pdf-page-v2",
  "score": 0.85,
  "preview": "摘要"
}
```

### ErrorResponse

```json
{
  "code": "VALIDATION_ERROR",
  "message": "message cannot be blank",
  "path": "/api/agent/chat/stream",
  "traceId": "uuid",
  "timestamp": "2026-12-23T10:00:00+08:00"
}
```

## 3.3 SSE 事件

| 事件 | payload |
|---|---|
| `status` | `{stage, message}` |
| `thinking` | `{delta}` |
| `session` | `{sessionId}` |
| `tool_call` | `{name, arguments}` |
| `tool_done` | `{name, failed, result}`，result 截断 500 字符 |
| `delta` | `{delta}` |
| `done` | `{sessionId, answer, appliedMode, toolResults?, ragHitCount, ragConfidence, citations}` |
| `error` | `{message}` |

## 3.4 错误码

| HTTP | code | 场景 |
|---|---|---|
| 400 | `VALIDATION_ERROR` | 参数/约束校验 |
| 400 | `BAD_REQUEST` | 非法参数 |
| 400 | `MISSING_PARAMETER` | 缺少 query 参数 |
| 400 | `INVALID_PARAMETER_TYPE` | 类型不匹配 |
| 400 | `INVALID_REQUEST_BODY` | JSON 不可读 |
| 404 | `NOT_FOUND` | 路径不存在 |
| 405 | `METHOD_NOT_ALLOWED` | 方法不支持 |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | Content-Type 不支持 |
| 502 | `DOWNSTREAM_ERROR` | 下游失败 |
| 500 | `INTERNAL_ERROR` | 未预期异常 |

## 3.5 上下文头

| 头 | 用途 |
|---|---|
| `Authorization` | 透传下游；本服务不校验 |
| `X-Trace-Id` / `traceId` / `X-B3-TraceId` | 链路 ID；缺失生成 UUID |
| `X-Session-Id` / `sessionId` | 会话 |
| `X-User-Id` / `userId` | 用户 |
| `X-Tenant-Id` / `tenantId` | 租户 |

响应回写 `X-Trace-Id`；下游透传全部上下文头。

## 3.6 下游 API 目录（12 个）

| 名称 | 方法 | 路径 | 关键参数 |
|---|---|---|---|
| `yieldStackedBarChart` | POST | `/yms/analysis/yield/stackedBarChart` | `type=stackedBarChart`、`binType` |
| `yieldExport` | POST | `/yms/analysis/yield/export` | `type=yield`、`binType` |
| `yieldBoxPlot` | POST | `/yms/analysis/yield/boxPlot` | `type=yieldBoxPlot`、`binType` |
| `stdfLotInforList` | POST | `/yms/stdf/stdfLotInfor/list` | `lotId`/`waferId`/时间/分页 |
| `stdfFileSearchSave` | POST | `/yms/stdf/fileSearch/save` | `searchPoolName`、`dataFrom=SYS`、`details` |
| `stdfFileSearchList` | POST | `/yms/stdf/fileSearch/list` | `searchPoolName?` |
| `stdfFileSearchInfo` | GET | `/yms/stdf/fileSearch/info/{id}` | `id` |
| `analysisFilterCondition` | POST | `/yms/analysis/filter/filterCondition` | 筛选条件 |
| `analysisFilterTestItem` | POST | `/yms/analysis/filter/testItem` | `searchId`、`lotInforIds` |
| `sysDashboardSave` | POST | `/yms/sys/dashboard/save` | `dashboardName`、`layout` |
| `sysDashboardDetail` | GET | `/yms/sys/dashboard/detail/{id}` | `id` |
| `sysDashboardUpdate` | POST | `/yms/sys/dashboard/update` | `id`、`dashboardName`、`layout` |

> `stdfFileSearchSave` 必须标记 `workflowOnly=true`；`sysDashboardSave/Update` 也必须标记 `workflowOnly=true`、`workflowName=generateDashboardJsonFile`。

## 3.7 存储契约

### PostgreSQL

| 表 | 关键字段 |
|---|---|
| `agent_rag_segment` | id, source, chunk_index, block_type, page_no, block_index, locator, processor, content, embedding VECTOR(512), created_at, updated_at |
| `agent_rag_meta` | table_name, meta_key, meta_value, updated_at |
| `agent_term_dictionary` | id, alias unique, canonical, description, source_type, confidence, hit_count, active |
| `agent_term_correction_log` | id, session_id, alias, canonical, message, strategy, created_at |
| `agent_term_rule` | id, rule_name unique, strategy, expression, priority, enabled, description, source_type |

索引：`agent_rag_segment` 建 source、block_type、embedding ivfflat cosine、content GIN 全文；术语表建 canonical/active 索引。

### Redis

| Key | TTL |
|---|---|
| `agent:chat:memory:<sessionId>` | 7 天 |
| `agent:term:alias:<alias>` | 12 小时 |

### MinIO

| 桶 | 路径 |
|---|---|
| `knowledge` | 知识文档 |
| `agent-export` | `exports/yyyyMMdd/<api>-<ts>-<uuid8>-<file>` |

本地兜底：`${java.io.tmpdir}/agent-exports/yyyyMMdd/`。

## 3.8 Prompt 资产（9 个）

| Prompt | 用途 | 输出 |
|---|---|---|
| `agent-system` | 主系统提示词 | 文本/工具调用 |
| `api-routing-rerank-system` | API 候选重排 | `{items:[{apiName,score,confidence}]}` |
| `chat-route-inference-system` | 路由复核 | `{route,confidence,toolScope,reason}` |
| `dashboard-dataset-reference-inference-system` | 看板数据集引用 | `{referenceType,searchId,datasetName,confidence}` |
| `dashboard-intent-inference-system` | 看板意图 | `{dashboardIntent,confidence,reason}` |
| `follow-up-intent-inference-system` | 续问意图 | `{action,confidence,reusePreviousTask,reason}` |
| `parameter-extraction-system` | 参数抽取 | JSON 参数对象 |
| `rag-rerank-system` | RAG 重排 | `{items:[{id,score,confidence}]}` |
| `time-range-inference-system` | 时间范围 | `{startTime,endTime,confidence}` |

要求：Prompt 版本化；模型输出必须容错解析；解析失败回退规则。

## 3.9 配置基线

| 配置 | 值 |
|---|---|
| 端口 | 18080 |
| 模型 | `deepseek-chat`；temperature 0；max-tokens 1024；60s；重试 2 |
| 下游 | 连接 3s；读 10s；连接池 200/100；舱壁 120；重试 2；熔断 50%/10s |
| 消息 | 1–4000 字符；sessionId ≤64 |
| 对话记忆 | 40 条；Redis 7 天 |
| RAG | 分块 500/80；表格 180–320/0；图片 120–260/0；召回 50/50；RRF k=60；重排 12/0.70/0.25；top6/4200 |
| API 路由 | 召回 5/5；0.30/0.55/0.15；高置信 0.72/0.08 |
| 决策门控 | 0.78/0.68/0.62/0.58；LLM 0.60 |
| 看板 | 意图 LLM 0.55；命令 LLM 0.45；24 列；22 类；待补全 15 分钟；状态 6 小时 |
| 数据集 | 1000/页 × 500 页；幂等 2 小时 |
| 导出 | 保留 3 天；预签名 24 小时 |
| 术语 | 学习 2 条/消息；术语表 12 条/1200 字符；缓存 30 分钟/12 小时 |
| 线程池 | stream 队列 800；prepare 队列 1200；停机 20 秒 |
# 4. 功能需求

> 本章为开发基线。每条 FR 包含：优先级/现状/重构处置、用户故事、触发与输入、主流程、关键规则、异常、输出、验收、证据、Python 要点。
> 证据行号对应 `1bb79af`（`2155/dev`）；仅用于追溯，不作为实现依赖。

## 4.1 A · 对话与会话

### FR-CHAT-001 流式对话

**P0 · [已实现] · [必须保持]**

- 用户故事：作为业务用户，我希望提问后逐字看到回答和工具状态。
- 触发/输入：`POST /api/agent/chat/stream`；`{sessionId?, message}`。
- 主流程：解析 sessionId → 清空记忆 → 发 `status/thinking` → 异步执行短路/通用链路 → 发 `session` → 回调 `thinking/tool_call/tool_done/delta` → 后处理 → 发 `done` → 清理。
- 规则：BR-CHAT-001/002/003/004。
- 异常：空/超长消息 400；模型/工具异常发 `error` 并结束；客户端断开时完成 emitter。
- 输出：`text/event-stream`；`done` 含 sessionId、answer、appliedMode、toolResults?、ragHitCount、ragConfidence、citations。
- 验收：Given 合法消息，Then 至少收到 `status`、`session`、`done`；Given 空消息，Then 400 `VALIDATION_ERROR`。
- 证据：`AgentController.java:269-478`。
- Python：ASGI 流式响应；逐事件 flush；异常也要发 `error`。

### FR-CHAT-002 同步详情对话

**P1 · [已实现] · [建议保持]**

- 用户故事：作为数据分析人员，我希望一次性拿到答案和引用。
- 触发/输入：`POST /api/agent/chat/detail`；同 ChatRequest。
- 主流程：解析会话 → 清空记忆 → 尝试单轮 STDF 工作流 → 否则 `chatWithDetail` → 返回答案、术语命中、RAG 命中、引用。
- 规则：BR-CHAT-001/002/003。
- 异常：不触发续问/看板短路；同步请求无 SSE 心跳，依赖 HTTP 超时。
- 输出：`ChatDetailResult{sessionId, answer, termHit, termHitCount, ragHitCount, citations}`。
- 验收：Given 知识问题，Then 返回 answer 与 citations；Given 一句话查询+保存，Then 命中单轮工作流。
- 证据：`AgentController.java:484-506`。
- Python：与流式共用引用筛选；设置总超时。

### FR-CHAT-003 会话 ID 与输入校验

**P0 · [已实现] · [必须保持]**

- 用户故事：作为调用方，我希望系统明确校验会话与消息。
- 触发/输入：所有 `/chat/*`；`sessionId` 可选 ≤64；`message` 必填 1–4000。
- 主流程：Bean/Pydantic 校验 → 解析 sessionId（空则 UUID，非空 trim）→ 服务层再次校验。
- 规则：BR-CHAT-001/002。
- 异常：sessionId 超 64、message 空/超长、非法 JSON 均 400。
- 输出：合法请求进入后续；非法返回 ErrorResponse。
- 验收：Given 不传 sessionId，Then 返回 UUID；Given message 4001 字符，Then 400。
- 证据：`ChatRequest.java`、`AgentController.java:1056-1061`。
- Python：Pydantic 字段约束；UUID 字符串 ≤64。

### FR-CHAT-004 每轮记忆清理与多轮上下文

**P1 · [已实现] · [可重新设计]**

- 用户故事：作为良率工程师，我希望多轮追问继承上一轮条件，但不被长历史拖慢。
- 触发/输入：同一 sessionId 连续对话。
- 主流程：每轮开始/结束清空 ChatMemory；多轮靠任务状态/图表上下文/看板状态显式存储。
- 规则：BR-CHAT-003。
- 异常：状态过期（6h/15m/2h）静默降级为新任务；多实例会串台。
- 输出：本轮回答；跨轮状态由显式 Store 承担。
- 验收：Given 连续两轮，When 第二轮“再加 wafer”，Then 继承上一轮条件；Given 状态过期，Then 按新任务处理且不报错。
- 证据：`AgentController.java:286`、`:442`。
- Python：不要依赖模型记忆实现多轮；显式 Store + TTL。

### FR-CHAT-005 SSE 事件协议

**P0 · [已实现] · [必须保持]**

- 用户故事：作为前端，我需要稳定事件名和字段。
- 触发/输入：流式对话过程。
- 主流程：按阶段发送事件；写操作用锁串行。
- 规则：BR-CHAT-004。
- 事件：`status{stage,message}`、`thinking{delta}`、`session{sessionId}`、`tool_call{name,arguments}`、`tool_done{name,failed,result}`、`delta{delta}`、`done{...}`、`error{message}`。
- 异常：发送失败记录并完成；`error` 后不再发 `done`。
- 输出：SSE 事件流。
- 验收：Given 成功对话，Then 事件名/字段符合；Given 工具调用，Then 先 `tool_call` 后 `tool_done`。
- 证据：`AgentController.java:288-430`。
- Python：`text/event-stream`、no-cache、逐条 flush。

### FR-CHAT-006 统一错误响应

**P0 · [已实现] · [必须保持]**

- 用户故事：作为调用方，我希望错误结构统一、可排障。
- 触发/输入：任意端点异常。
- 主流程：全局异常处理器映射 HTTP 状态、错误码，填充 traceId。
- 规则：BR-CHAT-005。
- 错误码：VALIDATION_ERROR、BAD_REQUEST、MISSING_PARAMETER、INVALID_PARAMETER_TYPE、INVALID_REQUEST_BODY、NOT_FOUND、METHOD_NOT_ALLOWED、UNSUPPORTED_MEDIA_TYPE、DOWNSTREAM_ERROR、INTERNAL_ERROR。
- 异常：不泄露堆栈/SQL/内部类名；traceId 可为空。
- 输出：`ErrorResponse{code,message,path,traceId,timestamp}`。
- 验收：Given 非法 JSON，Then 400 INVALID_REQUEST_BODY；Given 下游不可达，Then 502 DOWNSTREAM_ERROR。
- 证据：`GlobalExceptionHandler.java`。
- Python：统一异常处理器；保留 code 字符串。

### FR-CHAT-007 请求上下文透传

**P1 · [已实现] · [建议保持]**

- 用户故事：作为运维，我希望日志和下游请求可用 traceId 串联。
- 触发/输入：任意请求；`X-Trace-Id`/`X-Session-Id`/`X-User-Id`/`X-Tenant-Id` 及别名。
- 主流程：解析或生成 traceId → 写 MDC/contextvars → 响应头回写 → 异步透传 → 下游注入 → 结束清理。
- 规则：BR-CHAT-006。
- 异常：头缺失时 traceId 自动生成，其余可为空；线程复用必须清 MDC。
- 输出：响应头 `X-Trace-Id`；下游头。
- 验收：Given 不传 traceId，Then 响应头有；Given 异步任务，Then 日志仍有同一 traceId。
- 证据：`TraceIdFilter.java:30-61`。
- Python：contextvars + 日志 filter；httpx 注入。

### FR-CHAT-008 响应模式

**P2 · [部分实现] · [可重新设计]**

- 用户故事：作为前端，我希望按场景拿到文本/数据/图表模式。
- 触发/输入：未来请求可带 responseMode；枚举 DATA_ONLY/TEXT_ONLY/CHART_ONLY/TEXT_AND_CHART。
- 主流程：当前旧实现固定 TEXT_ONLY；Python 版保留字段与枚举，不实现图表模式。
- 规则：BR-CHAT-007。
- 异常：未知值回退 TEXT_ONLY。
- 输出：`appliedMode`。
- 验收：Given 当前范围，Then `appliedMode=TEXT_ONLY`；Given 未来启用图表模式，Then 需新增前端契约。
- 证据：`ResponseMode.java`、`AgentController.java:280`。
- Python：保留枚举；不要虚假承诺图表模式。

## 4.2 B · 意图识别与路由

### FR-ROUTE-001 三级短路优先级

**P0 · [已实现] · [建议保持]**

- 用户故事：作为业务用户，我希望明确操作直接执行，不被模型自由发挥。
- 触发/输入：`/chat/stream` 用户消息 + 会话状态。
- 主流程：续问工作流 → 单轮 STDF 工作流 → 看板直出 → 通用链路；任一命中即返回。
- 规则：BR-ROUTE-001。
- 异常：短路异常直接返回错误（C1-Q1），不继续下一条；PPT 导出意图排除出看板直出。
- 输出：短路结果或进入通用链路。
- 验收：Given “保存上面的结果”，Then 命中续问；Given “查 N20L28 并保存成 A”，Then 命中单轮；Given “生成良率看板”，Then 命中直出。
- 证据：`AgentController.java:302-323`。
- Python：显式策略链，顺序固定。

### FR-ROUTE-002 续问意图识别

**P0 · [已实现] · [建议保持]**

- 用户故事：作为良率工程师，我希望“保存上面的结果/再按机台拆”能延续上一轮任务。
- 触发/输入：同一 sessionId 有任务状态或最近工具记录。
- 主流程：读取/重建任务状态 → 启发式判断（≥0.86 直采）→ 否则 LLM（冲突 ≥0.70 采纳）→ 仅 `OPERATE_ON_RESULT` 且 confidence ≥0.70 进入 handler。
- 规则：BR-ROUTE-002。
- 异常：无状态放行；LLM 失败回退启发式；写接口不建立续问状态。
- 输出：WorkflowExecutionResult 或 null。
- 验收：Given 上一轮 STDF 查询，When “保存成数据集 A”，Then 命中续问保存；Given 无历史，Then 不命中。
- 证据：`FollowUpWorkflowService.java:45-79`、`FollowUpIntentService.java:47-63`。
- Python：启发式优先、LLM 兜底；LLM 失败不影响主流程。

### FR-ROUTE-003 单轮 STDF 工作流判定

**P1 · [缺失原实现] · [必须保持行为]**

- 用户故事：作为芯片测试人员，我希望一句话完成查询+保存+看板。
- 触发/输入：续问未命中，消息同时含查询与保存意图。
- 主流程：按 4.5.1 动作拆分规则提取数据集名/保存意图/看板意图 → 剥离动作尾段得查询句 → 路由到 `stdfLotInforList` → 保存 → 可选看板。
- 规则：BR-DATASET-009、BR-ROUTE-001。
- 异常：查询目标不是 STDF 则放行；保存失败不生成看板。
- 输出：保存结果 / 保存+看板结果。
- 验收：Given “查 N20L28 保存成 A 并生成看板”，Then 保存成功并生成看板；Given 普通查询，Then 不触发保存。
- 证据：`SingleTurnStdfDatasetWorkflowService.java:88-140`；原 Analyzer 缺失，规则见 4.5.1。
- Python：先实现 4.5.1 的确定性规则，再接管。

### FR-ROUTE-004 看板意图识别

**P0 · [已实现] · [建议保持]**

- 用户故事：作为良率/工艺人员，我希望“做个良率箱线图看板”直接生成配置。
- 触发/输入：前两条短路未命中；消息含看板/图表/参数修改信号。
- 主流程：排除 PPT → 加载模板/当前图表/待补全 → 查询条件否决 → 关键词 heuristic → 有候选信号才 LLM 复核（≥0.55 采纳，否则回退）。
- 规则：BR-ROUTE-003。
- 异常：LLM 失败回退规则；会话已有图表时必须同时有改图/生成动作与图名/指代，避免“导出 Excel”误判。
- 输出：true/false。
- 验收：Given “生成良率箱线图看板”，Then 命中；Given “导出 Excel”/“筛选 lot_id=N20L28”，Then 不命中。
- 证据：`DashboardJsonComposerService.java:237-330`。
- Python：关键词表可配置；保留规则+LLM 复核。

### FR-ROUTE-005 术语归一

**P1 · [已实现] · [建议保持]**

- 用户故事：作为设备管理人员，我希望“机台/设备”按标准词理解。
- 触发/输入：通用链路准备输入；消息 + 术语词典/规则/Redis。
- 主流程：整句子串匹配（最长别名优先）→ token 匹配 → markUsed → 替换标准词 → 生成术语表 Prompt。
- 规则：BR-TERM-002/009/010。
- 异常：无命中返回原消息；Redis 不可用回源 DB；术语表超 12 条/1200 字符截断。
- 输出：`EnrichedMessage{originalMessage, normalizedMessage, glossaryPrompt, mappings}`。
- 验收：Given `yield→良率`，When “yield 趋势”，Then 归一化含“良率”；Given 20 条命中，Then 术语表最多 12 条。
- 证据：`TermService.java:230-289`。
- Python：保留整句匹配与最长别名优先；不要只靠分词。

### FR-ROUTE-006 RAG 并行检索

**P1 · [已实现] · [建议保持]**

- 用户故事：作为工艺人员，我希望“为什么良率下降”先查知识库。
- 触发/输入：通用链路准备输入；归一化问题。
- 主流程：与时间推断、API 召回并行执行 `retrieveContextWithMeta`；返回上下文/命中数/置信度/命中。
- 规则：BR-ROUTE-010。
- 异常：无命中不阻塞工具；RAG 异常进入统一错误处理。
- 输出：`RetrievalContext{context,hitCount,confidence,hits}`。
- 验收：Given 知识问题且有内容，Then hitCount>0；Given 无内容，Then 不阻塞工具查询。
- 证据：`AgentChatService.java:396-400`、`RagService.java:538`。
- Python：asyncio 并行；RAG 失败可单独降级。

### FR-ROUTE-007 时间范围推断

**P1 · [已实现] · [建议保持]**

- 用户故事：作为良率工程师，我希望“最近一周/今年 3 月”转成查询时间条件。
- 触发/输入：消息含时间语义。
- 主流程：LLM 输出 `{startTime,endTime,confidence}`；≥0.60 采用；否则规则兜底（本月/今年 X 月）。
- 规则：BR-ROUTE-006。
- 异常：LLM 失败规则兜底；无时间语义返回空。
- 输出：时间范围提示文本。
- 验收：Given “最近一周”，Then 产出起止时间；Given “今年 3 月”，Then 规则兜底。
- 证据：`TimeRangeSemanticService.java`、`AgentProperties.java:1272-1297`。
- Python：时区 Asia/Shanghai；保留双通道。

### FR-ROUTE-008 API 语义召回与重排

**P0 · [已实现] · [建议保持]**

- 用户故事：作为芯片测试人员，我希望系统从 12 个接口中选对目标。
- 触发/输入：通用链路准备；消息 + API 目录 + 参数别名。
- 主流程：Embedding+词法召回 top5 → 参数/时间/固定值/默认值 → LLM 重排 → 融合 `recall*0.30+llm*0.55+coverage*0.15`（无 LLM 时 `recall*0.70+coverage*0.30`）→ 取 top5 → 高置信 confidence≥0.72 且 margin≥0.08。
- 规则：BR-ROUTE-004。
- 异常：无召回返回空；LLM 失败用召回+覆盖率兜底；缺必填仍可选中并标记缺失。
- 输出：`RoutingDecision{selected,highConfidence,candidates,extractedParams}`。
- 验收：Given “查 N20L28 的 STDF 数量”，Then 选中 `stdfLotInforList`；Given “导出良率 Excel”，Then 选中 `yieldExport`。
- 证据：`ApiRoutingService.java:120-224`、`:496-501`。
- Python：复现召回+融合公式；Embedding 变更需回归集。

### FR-ROUTE-009 路由决策门控

**P0 · [已实现] · [建议保持]**

- 用户故事：作为业务用户，我希望系统在“查数据/问知识”间正确选择，不确定先澄清。
- 触发/输入：API 路由结果 + RAG 结果 + 意图词 + 缺参。
- 主流程：工具分 `confidence*0.55+score*0.25` + 高置信/无缺参/强意图/实时意图加分 − 缺参扣分；知识分 `ragConfidence*0.75+min(0.20,hits*0.04)` + 知识意图加分 − 0.08；按 0.78/0.68/0.62/0.58 判定 TOOL/RAG/MIXED/UNCERTAIN。
- 规则：BR-ROUTE-005。
- 异常：门控关闭直接 MIXED+全工具；不确定且 forceClarify 返回 UNCERTAIN。
- 输出：`ExecutionPolicy{mode,useToolAssistant,narrowToolScope,toolScore,ragScore,reason}`。
- 验收：Given “查 N20L28 良率”，Then TOOL；Given “良率为什么下降”，Then RAG；Given 两者都弱，Then UNCERTAIN。
- 证据：`AgentChatService.java:566-652`。
- Python：逐项复现公式与阈值；reason 保留。

### FR-ROUTE-010 LLM 路由复核与工具收窄

**P0 · [已实现] · [建议保持]**

- 用户故事：作为业务用户，我希望规则拿不准时模型复核，但不扩大工具范围。
- 触发/输入：硬规则已产出 ExecutionPolicy。
- 主流程：LLM 输出 `{route,confidence,toolScope,reason}`；<0.60 或解析失败用硬规则；≥0.60 按 TOOL/RAG/MIXED/UNCERTAIN 合并；RAG 证据不足降级 TOOL/UNCERTAIN；`EXECUTION_ONLY` 只给执行工具。
- 规则：BR-ROUTE-009/010。
- 异常：LLM 异常静默回退；通过 narrowToolScope 与执行工具集收口。
- 输出：最终 ExecutionPolicy。
- 验收：Given 硬规则 TOOL 且 LLM 高置信 TOOL，Then 保持；Given LLM 判 RAG 但无命中，Then 降级；Given 高置信选中 API，Then 工具集收窄。
- 证据：`AgentChatService.java:689-838`。
- Python：结构化 JSON + 硬规则兜底；工具收窄是安全边界。

### FR-ROUTE-011 Prompt 预算拼装

**P1 · [已实现] · [可重新设计]**

- 用户故事：作为平台方，我希望上下文可控。
- 触发/输入：原问题、归一化问题、术语表、RAG、时间、API 候选、路由指引、执行策略。
- 主流程：按预算截断并拼装；总 16,000；问题 1,800；归一化 1,600；术语 1,200；时间 500；候选 1,800；路由 1,800；策略 900。
- 规则：BR-ROUTE-007。
- 异常：超预算按优先级截断；关键字段缺失保留问题与策略。
- 输出：最终 Prompt。
- 验收：Given 超长 RAG，Then 最终 ≤16,000；Given 各段超长，Then 用户问题仍完整 ≤1,800。
- 证据：`AgentChatService.java:51-59`、`:447`。
- Python：建议按 token 计数；预算可配置。

### FR-ROUTE-012 路由预处理与历史参数继承

**P1 · [已实现] · [建议保持]**

- 用户故事：作为良率工程师，我希望“再加 wafer 条件”继承上一轮批次/产品。
- 触发/输入：同一 sessionId 有历史工具记录/任务状态。
- 主流程：读取/重建任务状态 → 续问补丁命中且 ≥0.70 时复用上一轮任务、合并 delta、强制路由基础 API → 否则正常路由并将历史参数作为 inferredParams → 若减少必填缺失则采用恢复路由。
- 规则：BR-ROUTE-002/004、BR-DATASET-008。
- 异常：无历史正常单轮；合并为空回退；历史 API 下线忽略偏好。
- 输出：`RoutingPreparation{inferredParams,preferredApiName,routingDecision}`。
- 验收：Given 上一轮 lotId=N20L28，When “再看 wafer 1”，Then 含 lotId+waferId；Given “改成批次 X”，Then 覆盖旧批次。
- 证据：`ChatRoutingPreparationService.java:52-160`。
- Python：区分追加/替换/删除；补中英别名。

### FR-ROUTE-013 Dashboard PPT 导出意图路由

**P2 · [部分实现] · [待实现]**

- 用户故事：作为数据分析人员，我希望“把看板导出成九宫格 PPT”走专用导出。
- 触发/输入：消息同时含 Dashboard/看板、PPT、导出/下载/生成。
- 主流程：命中 PPT 导出 → 强制 TOOL、useToolAssistant、narrowToolScope → 跳过 API 目录检索 → 注入专用路由指引 → 引导 `exportDashboardPpt`。
- 规则：BR-ROUTE-008、BR-EXPORT-011。
- 异常：PPT 实现缺失时返回明确错误；用户只给看板名称允许。
- 输出：路由策略 + 专用 Prompt；最终文件响应。
- 验收：Given “把看板导出成 PPT”，Then 不走看板直出而走 PPT 工具；Given “导出看板 JSON”，Then 不走 PPT。
- 证据：`AgentChatService.java:429-447`、`DashboardJsonComposerService.java:242-247`。
- Python：先实现意图与路由；PPT 生成按 FR-EXPORT-004。

## 4.3 C · 实时业务数据查询

### FR-QUERY-001 API 目录发现

**P1 · [已实现] · [建议保持]**

- 用户故事：作为数据分析人员，我希望系统知道有哪些接口可用。
- 触发/输入：模型调用 `listAvailableApis` / `searchRelevantApis(userQuery, topK)`。
- 主流程：`listAvailableApis` 返回目录文本；`searchRelevantApis` 语义检索 topN。
- 规则：API 目录配置（禁用默认不返回）。
- 异常：目录空返回空；禁用 API 不返回。
- 输出：目录文本/候选列表。
- 验收：Given 目录加载，Then 返回 12 个 API 名称与描述；Given “良率导出”，Then `yieldExport` 在前列。
- 证据：`ApiToolService.java:66-88`、`ApiCatalogService.java`。
- Python：目录 JSON 复用；返回长度可控。

### FR-QUERY-002 下游 API 调用

**P0 · [已实现] · [必须保持]**

- 用户故事：作为芯片测试人员，我希望查到实时数据而不是编造。
- 触发/输入：模型调用 `callHttpApi(apiName, params)`。
- 主流程：归一化参数 → workflowOnly 检查 → `DownstreamApiInvoker.invoke` → 压缩响应 → 记录工具调用。
- 规则：BR-QUERY-003/005/009。
- 异常：API 不存在/缺参/类型错误/下游超时/5xx 均返回工具错误，不抛未处理异常。
- 输出：下游文本/JSON；文件返回 FILE。
- 验收：Given `stdfLotInforList` 合法参数，Then 返回下游 JSON；Given 不存在 apiName，Then 可读错误。
- 证据：`ApiToolService.java:120-167`、`DownstreamApiInvoker.java:96-148`。
- Python：httpx 统一客户端；写接口不自动重试。

### FR-QUERY-003 参数分类、校验与固定值

**P0 · [已实现] · [建议保持]**

- 用户故事：作为业务用户，我希望不要传错/漏传参数。
- 触发/输入：选中 API + 参数 Map + API 定义。
- 主流程：按 PATH/QUERY/BODY 分类 → 固定值覆盖冲突 → 默认值补空 → 必填校验 → 类型校验 → strict 时拒绝未定义参数，否则按方法放 query/body。
- 规则：BR-QUERY-004。
- 异常：固定值冲突以固定值为准；未定义且 strict 报错；类型不匹配报错。
- 输出：分类后的 path/query/body。
- 验收：Given 缺 `binType`，Then 报缺少必填；Given 固定 `type=stackedBarChart` 且用户传其他值，Then 以固定值为准。
- 证据：`DownstreamApiInvoker.java:426-490`。
- Python：Pydantic/数据类建模；保留 fixed/default/required/type 语义。

### FR-QUERY-004 参数语义抽取与别名

**P1 · [已实现] · [建议保持]**

- 用户故事：作为设备管理人员，我希望“批次号/晶圆号”映射到接口参数。
- 触发/输入：用户消息 + 候选 API 参数定义 + 别名表 + 时间范围。
- 主流程：LLM 结构化抽取 → 叠加 inferredParams → 规则提取补位（key=value/JSON）→ 别名/描述选项/API 特定规则/预设值。
- 规则：BR-ROUTE-004、BR-QUERY-004。
- 异常：LLM 失败规则兜底；中文别名未配置可能抽不到；区分测试开始时间与入库时间。
- 输出：抽取后的参数 Map。
- 验收：Given “批次号 N20L28”，Then `lotId=N20L28`；Given “测试开始时间从 2026-01-01”，Then 用 `startTimeFrom`。
- 证据：`ApiRoutingService.java:336-365`、`default-apis.json` 的 `paramAliases`。
- Python：别名表复用；LLM 输出严格 JSON Schema。

### FR-QUERY-005 鉴权与上下文头透传

**P0 · [已实现] · [必须保持]**

- 用户故事：作为平台方，我希望下游能识别用户/租户，且本服务不保存凭证。
- 触发/输入：每次下游调用；`Authorization` + `X-*`。
- 主流程：从上下文/请求读取 Authorization → 缺失抛参数错误 → 从 MDC/请求头读上下文 → 写下游请求。
- 规则：BR-QUERY-003。
- 异常：缺 Authorization 不调用下游；异步依赖 MDC 透传。
- 输出：下游请求头。
- 验收：Given 传 Bearer，Then 下游收到同一头；Given 不传，Then 返回缺鉴权错误。
- 证据：`DownstreamApiInvoker.java:387-410`。
- Python：contextvars；httpx 统一注入；不落日志/DB。

### FR-QUERY-006 下游韧性保护

**P1 · [已实现] · [建议保持]**

- 用户故事：作为运维，我希望下游抖动时重试/熔断，不拖垮 Agent。
- 触发/输入：每次 invoke。
- 主流程：Bulkhead → CircuitBreaker → Retry 包装请求。
- 规则：BR-QUERY-001/002。
- 异常：舱壁满/熔断打开快速失败；重试 2 次仍失败返回错误；写接口禁用自动重试。
- 输出：下游响应或错误。
- 验收：Given 连续失败，Then 熔断打开后快速失败；Given 一次瞬时失败，Then 重试成功。
- 证据：`DownstreamApiInvoker.java:87-105`、`application.yml:398-414`。
- Python：tenacity + circuitbreaker；写接口不重试。

### FR-QUERY-007 文件响应与下载

**P1 · [已实现] · [建议保持]**

- 用户故事：作为数据分析人员，我希望导出的 Excel/图片可直接下载。
- 触发/输入：下游返回二进制/附件。
- 主流程：判断二进制 → 存 MinIO agent-export → 失败回退本地 → 返回 FILE 元信息。
- 规则：BR-QUERY-006、BR-EXPORT-002/003。
- 异常：文件空报错；MinIO 不可用本地兜底；预签名过期需重新导出。
- 输出：`{responseType:FILE, apiName, status, storageType, fileName, contentType, size, downloadUrl, bucket?, objectKey?, localPath?}`。
- 验收：Given 下游 xlsx，Then FILE + 可下载 URL；Given MinIO 不可用，Then storageType=LOCAL。
- 证据：`DownstreamApiInvoker.java:504-545`。
- Python：boto3/minio；预签名 24h；本地防穿越。

### FR-QUERY-008 工具结果压缩与答案对齐

**P1 · [已实现] · [建议保持]**

- 用户故事：作为业务用户，我希望回答基于真实结果且不被超长 JSON 淹没。
- 触发/输入：工具响应、模型答案。
- 主流程：>12,000 字符压缩（20 字段/5 数组项/600 字符串/深度 4）→ 工具记录保留 2,000 字符预览 → 最终答案缺依据时追加/对齐。
- 规则：BR-QUERY-007/008。
- 异常：JSON 解析失败按原文截断；关键字段被截断可能影响完整性。
- 输出：压缩结果、对齐答案。
- 验收：Given 20k JSON，Then 模型可见 ≤12k；Given 答案缺关键结果，Then 后处理补齐。
- 证据：`ToolResponseCompactionService.java:22-26`、`ToolCallResultService.java:80`。
- Python：可重写压缩，但关键字段白名单保留。

### FR-QUERY-009 受控写接口保护

**P0 · [已实现] · [必须保持]**

- 用户故事：作为平台方，我希望模型不能绕过工作流直接写。
- 触发/输入：模型调用 `callHttpApi`。
- 主流程：命中 `workflowOnly` 直接返回拒绝，不调用下游。
- 规则：BR-QUERY-005。
- 异常：`sysDashboardSave/Update` 也必须标记；未标记写接口需治理。
- 输出：`{responseType:TEXT,status:ERROR,apiName,operationType,workflowOnly:true,workflowName,message}`。
- 验收：Given `stdfFileSearchSave` 直接调用，Then 拒绝且不请求下游；Given 工作流工具，Then 正常执行。
- 证据：`ApiToolService.java:368-387`。
- Python：工具 dispatcher 前置硬拦截。
## 4.4 D · 知识库问答（RAG）

### FR-RAG-001 启动异步索引

**P1 · [已实现] · [建议保持]**

- 用户故事：作为知识库维护者，我希望服务启动后知识库自动可用。
- 触发/输入：应用启动；MinIO `knowledge` 文档；`sync-on-startup=true`。
- 主流程：异步提交全量重建 → 扫描对象 → 签名判断 → 解析/分块/向量化/写入 → 记录签名。
- 规则：BR-RAG-001/014。
- 异常：MinIO 不可达记录错误不阻塞启动；源为空且 `clear-on-empty-source=false` 保留旧索引。
- 输出：索引分段数；日志。
- 验收：Given MinIO 有文档，Then 分段数>0；Given MinIO 不可达，Then 服务仍可用。
- 证据：`RagService.java:98-137`。
- Python：lifespan 后台任务；失败可重试。

### FR-RAG-002 手动重建索引

**P0 · [已实现] · [必须保持]**

- 用户故事：作为运维，我希望文档更新后手动刷新索引。
- 触发/输入：`POST /api/agent/rag/reindex`。
- 主流程：扫描 → 签名相同则跳过 → 删除不存在 source → 变化 source 重新解析/分块/向量化/upsert → 返回分段数。
- 规则：BR-RAG-014。
- 异常：并发重建加锁串行；空源按配置清空/保留。
- 输出：`{success:true,segments:int}`。
- 验收：Given 文档未变，Then 跳过并返回现有数；Given 新增文档，Then 分段数增加。
- 证据：`RagService.java:160-237`。
- Python：签名幂等 + 增量更新；可重入。

### FR-RAG-003 MinIO 文档扫描与过滤

**P1 · [已实现] · [建议保持]**

- 用户故事：作为知识库维护者，我希望只处理支持的格式和大小。
- 触发/输入：桶 `knowledge`、前缀、最大对象数、扩展名、最大文件大小。
- 主流程：列对象 → 过滤扩展名/大小 → 生成 `source=bucket/object` → 返回元信息。
- 规则：BR-RAG-001/002。
- 异常：桶不存在自动创建；超限跳过并记录。
- 输出：`RagObjectMeta` 列表。
- 验收：Given pdf/docx，Then 扫描；Given exe/zip，Then 过滤。
- 证据：`MinioRagDocumentLoader.java:64-100`。
- Python：boto3/minio 分页列举；source 稳定。

### FR-RAG-004 文档解析

**P1 · [已实现/OCR部分实现] · [建议保持]**

- 用户故事：作为工艺人员，我希望 PDF/Word/Excel/PPT 内容可检索。
- 触发/输入：对象字节、文件名、Content-Type。
- 主流程：按扩展名选择 Tika/专用解析器；PDF 按页、PPT 按幻灯片/形状/表格拆块；图片 OCR；限制字符数与耗时。
- 规则：BR-RAG-002/003。
- 异常：解析超时跳过；OCR 关闭时扫描件可能为空；超大截断 20 万字符。
- 输出：`RagDocument`（blocks、pageNo、blockIndex、locator、processor）。
- 验收：Given 文本 PDF，Then 按页文本；Given 扫描 PDF 且 OCR 关闭，Then 可能为空并跳过。
- 证据：`RagDocumentParser.java:118-560`。
- Python：PyMuPDF/python-docx/openpyxl/python-pptx；OCR 可选。

### FR-RAG-005 文本清洗

**P2 · [已实现] · [建议保持]**

- 用户故事：作为知识库维护者，我希望页眉页脚/页码/版权不污染检索。
- 触发/输入：解析后文本。
- 主流程：折叠空白 → 识别重复页眉页脚 → 去样板行 → 计算符号/替换字符比例 → 丢弃噪声。
- 规则：BR-RAG-004。
- 异常：表格/代码页可能误删；中英文混排按字符比例。
- 输出：清洗文本 + 质量分。
- 验收：Given “第 1 页/共 10 页”，Then 样板行去除；Given 正常正文，Then 不误删。
- 证据：`application.yml:179-194`、`RagTextCleaner`。
- Python：正则/阈值可移植；保留原文回溯。

### FR-RAG-006 分块、合并与质量过滤

**P1 · [已实现] · [建议保持]**

- 用户故事：作为良率工程师，我希望检索片段完整但不过长。
- 触发/输入：清洗文本、块类型。
- 主流程：文本 500/80 递归切分；表格 180–320/0 并保留表头；图片 120–260/0；合并短段上限 520；按有效字符/质量分丢弃噪声。
- 规则：BR-RAG-005/006。
- 异常：表格单行按字符兜底；超长无标点按字符切分。
- 输出：`PreparedSegment` 列表。
- 验收：Given 600 字文本，Then ≥2 段且重叠 80；Given 3 行表格，Then 每段保留表头。
- 证据：`RagService.java:639-707`、`:1052-1152`。
- Python：可换分块器；保留表头/重叠规则。

### FR-RAG-007 向量化与 pgvector 存储

**P0 · [已实现] · [必须保持 Schema]**

- 用户故事：作为平台方，我希望知识片段可语义检索且不依赖外部 Embedding 服务。
- 触发/输入：分段文本。
- 主流程：bge-small-zh-v1.5 批量向量化（64/批）→ 写 `agent_rag_segment` → 建 ivfflat/GIN 索引。
- 规则：BR-RAG-007。
- 异常：维度不一致重建 embedding 列/索引；批次失败整体索引失败。
- 输出：`StoredSegment` 列表、分段数。
- 验收：Given 模型，Then `embedding VECTOR(512)`；Given 维度不匹配，Then 检测并重建。
- 证据：`PgVectorRagRepository.java:60-82`。
- Python：sentence-transformers + pgvector；沿用 512 维。

### FR-RAG-008 混合召回与 RRF

**P0 · [已实现] · [建议保持]**

- 用户故事：作为工艺人员，我希望语义和关键词都能命中。
- 触发/输入：查询文本。
- 主流程：向量 top50（最低 0.42）→ 全文 top50 → 关键词 top50 → RRF（k=60，权重 1.0/1.0）→ 去重/截断 20 → 向量全低分保留 top1。
- 规则：BR-RAG-008/009。
- 异常：向量无命中走全文/关键词；全无命中返回空。
- 输出：融合候选列表。
- 验收：Given 关键词一致，Then 关键词通道命中；Given 语义相近无关键词，Then 向量通道命中。
- 证据：`RagService.java:1240-1310`、`:1578-1630`。
- Python：RRF 公式可移植；保留中文 2–4 字 n-gram。

### FR-RAG-009 启发式与 LLM 重排

**P1 · [已实现] · [建议保持]**

- 用户故事：作为良率工程师，我希望最相关证据排最前。
- 触发/输入：融合候选。
- 主流程：关键词覆盖率启发式 → 前 12 条 LLM 打分 → `rankPrior*(1-0.70)+llmScore*0.70` → LLM 置信度 <0.25 回退原排序。
- 规则：BR-RAG-010。
- 异常：LLM 失败回退；候选 <2 不调用。
- 输出：重排候选。
- 验收：Given 候选 ≥2，Then 尝试 LLM；Given LLM 低置信，Then 保持原排序。
- 证据：`RagService.java:1313-1370`。
- Python：JSON 容错；失败不阻断。

### FR-RAG-010 上下文拼装与引用筛选

**P0 · [已实现] · [建议保持]**

- 用户故事：作为数据分析人员，我希望回答带来源且不展示无关引用。
- 触发/输入：重排候选、查询、最终答案、工具结果。
- 主流程：top6/4200 拼上下文（带 source/blockType/pageNo/locator/score 头）→ 计算置信度 → 最终答案后筛选引用：有工具不展示、最多 3 条、按 source+chunk 去重。
- 规则：BR-RAG-011/012/013。
- 异常：超预算截断；低置信按兜底条件决定。
- 输出：`RetrievalContext`；`ChatCitation` 列表。
- 验收：Given 10 条候选，Then 上下文 ≤4200/≤6 条；Given 有工具调用，Then citations 为空。
- 证据：`RagService.java:565-613`、`CustomerCitationService.java:42-175`。
- Python：先实现“有工具不展示/最多 3/按 source 去重”，再对齐置信度兜底。

### FR-RAG-011 知识检索工具与调试接口

**P1 · [已实现] · [建议保持]**

- 用户故事：作为模型/运维，我希望既能检索知识也能调试命中。
- 触发/输入：`retrieveKnowledgeContext(query)`；`/rag/stats`、`/rag/retrieve`。
- 主流程：工具返回 `{responseType:RAG,status:OK,query,hitCount,confidence,context}` 并记录；调试返回 source/chunk/blockType/pageNo/blockIndex/locator/processor/score/content(300)。
- 规则：BR-RAG-011/012。
- 异常：query 空/RAG 不可用返回错误。
- 输出：工具 JSON；调试 JSON。
- 验收：Given 有命中，Then hitCount>0；Given query 空，Then status=ERROR。
- 证据：`ApiToolService.java:90-118`、`AgentController.java:520-547`。
- Python：工具返回模型可读文本；调试接口保留。

## 4.5 E · 数据集工作流

### 4.5.1 动作拆分规则（本文档定义，替代缺失实现）

旧实现 `StdfDatasetOperationIntentAnalyzer` 缺失。Python 版按以下确定性规则实现。

**数据集名称提取**（按优先级）：

1. `(?:数据集名称|数据集名|dataset\s*name|search\s*pool\s*name|searchpoolname)\s*(?:是|为|叫做|叫|名叫)?\s*[:：=]?\s*(?:"([^"]+)"|'([^']+)'|([^,，。；;\n\r]+))`
2. `(?:保存|存为|存成|保存为|保存成|落库|存到)\s*(?:成|为|到)?\s*(?:数据集)?\s*([\p{IsHan}A-Za-z0-9_\-]{1,64})`
3. `(?:数据集|dataset)\s*([\p{IsHan}A-Za-z0-9_\-]{1,64})`

名称清洗：去首尾引号/反引号、trim；空则视为未提供。

**保存意图**：消息命中 `保存|存为|存成|保存为|保存成|落库|存数据集|存查询池` 且（有数据集名或出现“数据集/查询池”）。

**看板意图**：消息命中 `看板|dashboard|图表|可视化` **且** 命中 `生成|创建|新建|做|画|导出`；或命中 `生成看板|创建看板|做看板`。

**查询片段**：从原消息中删除数据集名称子句、保存动作子句、看板动作子句及尾部连接词（然后/随后/接着/之后/再/并且/并/同时），压缩空白；为空则用原消息。

**接管条件**：

- 保存意图成立；
- 查询片段路由到 `stdfLotInforList`，且其候选分 ≥ `max(0.55, 选中分-0.10)`；
- 否则放行到通用链路。

### FR-DATASET-001 查询结果保存为数据集

**P0 · [已实现] · [必须保持]**

- 用户故事：作为芯片测试人员，我希望把查询结果沉淀为数据集。
- 触发/输入：`saveStdfDatasetByQuery(datasetName, queryParams?)`。
- 主流程：清洗名称（空→NEEDS_CONFIRMATION）→ 解析条件（显式优先，否则会话+路由；剥分页；空→NEEDS_CONFIRMATION）→ 查同名 → 全量分页拉取 → `stdfFileSearchSave` → 写幂等缓存/上下文。
- 规则：BR-DATASET-001/002/003/005/007。
- 异常：名称/条件空追问；无结果 NEEDS_CONFIRMATION；拉不全 ERROR；下游失败 ERROR。
- 输出：SUCCESS/NEEDS_CONFIRMATION/ERROR JSON（datasetName/datasetId/recordCount/message）。
- 验收：Given 名称 A + lotId=N20L28，Then SUCCESS 且 datasetId 有效；Given 无查询条件，Then NEEDS_CONFIRMATION。
- 证据：`StdfDatasetWorkflowService.java:81-151`。
- Python：写接口不重试；全量拉取建议流式写入。

### FR-DATASET-002 续问保存数据集

**P1 · [缺失原实现] · [必须保持行为]**

- 用户故事：作为良率工程师，我希望“把上面的结果保存成 A”复用上一轮条件。
- 触发/输入：上一轮 STDF 查询；续问意图 OPERATE_ON_RESULT 且 confidence ≥0.70。
- 主流程：判定 STDF 任务 → 按 4.5.1 提取名称/保存意图 → 复用上一轮条件（改条件时合并 delta）→ 保存 → 可选看板。
- 规则：BR-DATASET-002/008/009。
- 异常：非 STDF 不接管；要生成看板则让给看板链路。
- 输出：保存/保存+看板结果。
- 验收：Given 上一轮 lotId=N20L28，When “保存成 A”，Then 条件含 lotId；Given “保存成 A 再生成看板”，Then 保存后生成看板。
- 证据：`StdfDatasetSaveContinuationHandler.java:69-132`；规则见 4.5.1。
- Python：先实现 4.5.1，再接入 handler。

### FR-DATASET-003 单轮查询 + 保存 + 看板

**P1 · [缺失原实现] · [必须保持行为]**

- 用户故事：作为芯片测试人员，我希望一句话完成查询、保存、看板。
- 触发/输入：续问未命中；消息同时含查询与保存意图。
- 主流程：按 4.5.1 提取名称/保存/看板意图 → 剥离动作尾段得查询句 → 路由 `stdfLotInforList`（不匹配放行）→ 保存 → 成功且要求看板则生成。
- 规则：BR-DATASET-009。
- 异常：非 STDF 放行；保存失败不生成看板。
- 输出：保存/保存+看板结果。
- 验收：Given “查 N20L28 保存成 A 并生成看板”，Then 保存并生成；Given 普通查询，Then 不保存。
- 证据：`SingleTurnStdfDatasetWorkflowService.java:88-140`；规则见 4.5.1。
- Python：动作拆分/查询清洗要单测。

### FR-DATASET-004 同名数据集更新

**P0 · [已实现] · [建议保持]**

- 用户故事：作为数据分析人员，我希望同名保存更新原数据集。
- 触发/输入：保存前；数据集名称。
- 主流程：`stdfFileSearchList` 按名称查 → 匹配 searchPoolName/datasetName/name → 取 id/searchId/datasetId → 保存带 id。
- 规则：BR-DATASET-003。
- 异常：查询失败按新建；同名多条取最近更新时间最新，无法判断则报错。
- 输出：existingDatasetId 或 null。
- 验收：Given 同名存在，Then 保存载荷含 id；Given 不存在，Then 不带 id。
- 证据：`StdfDatasetWorkflowService.java:214-247`。
- Python：大小写不敏感；同名多条策略固化。

### FR-DATASET-005 全量分页拉取与失败保护

**P0 · [已实现] · [建议保持]**

- 用户故事：作为平台方，我希望数据集是完整快照。
- 触发/输入：保存工作流；查询条件。
- 主流程：每页 1000 条、最多 500 页；首页读总数；累加；达到总数或本页不足 1000 且无更多停止；总数存在且未拉全则失败。
- 规则：BR-DATASET-004。
- 异常：单页无记录且总为空→提示补充条件；超过 50 万→失败。
- 输出：完整记录或失败消息。
- 验收：Given 总数 2500，Then 3 页/2500 条；Given 60 万，Then 失败提示缩小范围。
- 证据：`StdfDatasetWorkflowService.java:249-298`。
- Python：流式/分批写入；失败不保存部分数据。

### FR-DATASET-006 幂等去重

**P1 · [已实现] · [建议保持]**

- 用户故事：作为平台方，我希望重复点击保存不重复写。
- 触发/输入：保存前；workflowName/sessionId/datasetName/queryParams。
- 主流程：规范化签名 → 查缓存 → 命中返回上次响应 → 未命中执行并写缓存。
- 规则：BR-DATASET-006。
- 异常：参数顺序不同但语义相同应命中；缓存 2 小时过期后重执行。
- 输出：缓存/新响应。
- 验收：Given 相同请求 2 小时内重复，Then 第二次返回缓存；Given 参数不同，Then 重新执行。
- 证据：`WorkflowOperationStore.java:26-62`。
- Python：规范化 JSON key + Redis TTL 2h。

### FR-DATASET-007 参数继承与合并

**P1 · [已实现] · [建议保持]**

- 用户故事：作为良率工程师，我希望“再加 wafer”保留原条件，“改成批次 X”覆盖。
- 触发/输入：上一轮参数、delta、用户消息。
- 主流程：继承上一轮 → 处理显式删除（删除词+提到参数名）→ 判定追加/替换（有追加词且无替换词为追加）→ 集合字段并集，其余覆盖。
- 规则：BR-DATASET-008。
- 异常：中文参数名与英文未别名映射可能删不掉；合并为空回退上一轮。
- 输出：合并参数 Map。
- 验收：Given 旧 lotId=N20L28，When “再加 wafer=1”，Then 两者都在；Given “改成 lotId=X”，Then 覆盖。
- 证据：`ContinuationParamMergeService.java:30-81`。
- Python：补中英别名；集合并集；明确删除语义。

### FR-DATASET-008 保存结果契约与上下文回写

**P0 · [已实现] · [必须保持]**

- 用户故事：作为前端/模型，我需要稳定保存结果；作为用户，我希望保存后能生成看板。
- 触发/输入：保存结束。
- 主流程：成功返回 SUCCESS+datasetId+recordCount+message；缺信息 NEEDS_CONFIRMATION；失败 ERROR；成功写会话上下文。
- 规则：BR-DATASET-007。
- 异常：datasetId 可为空仍算成功；下游消息优先透传。
- 输出：JSON 文本。
- 验收：Given 成功，Then status=SUCCESS、workflowStatus=SUCCEEDED、recordCount>0；Given 成功无 datasetId，Then 仍 SUCCESS 且提示已提交。
- 证据：`StdfDatasetWorkflowService.java:575-640`。
- Python：结构稳定；上下文带 searchId/datasetName。

## 4.6 F · 看板生成与调整

### FR-DASH-001 看板指令解析

**P0 · [已实现] · [建议保持]**

- 用户故事：作为良率/工艺人员，我希望“加箱线图/删直方图/清空”被正确理解。
- 触发/输入：`generateDashboardJsonFile` 或看板短路；指令 + 可选 action/chartTypes/scope。
- 主流程：归一化 → 解析 hint → 关键词识别 ADD/REMOVE/CLEAR/REPLACE/MODIFY → 识别目标类型/全部图 → NEW 时非 CLEAR 转 REPLACE。
- 规则：BR-DASH-001/002/003。
- 异常：只说“生成 dashboard/json”默认全部；CLEAR 清空类型；未识别类型保留当前或追问。
- 输出：`DashboardCommand{operation,targetTypes,allCharts,normalizedInstruction,scope}`。
- 验收：Given “加一个箱线图”，Then ADD + yieldBoxPlotChart；Given “清空看板”，Then CLEAR；Given “新建看板”，Then scope=NEW。
- 证据：`DashboardJsonComposerService.java:2084-2239`。
- Python：关键词可配置；显式 hint 优先。

### FR-DASH-002 数据集解析与绑定

**P0 · [已实现] · [建议保持]**

- 用户故事：作为数据分析人员，我希望看板绑定正确数据集。
- 触发/输入：看板指令、会话状态、最近工具上下文。
- 主流程：显式 searchId → LLM 引用判定（≥0.45）→ 显式名称正则查列表 → 会话 searchId → 最近工具上下文 → 追问。
- 规则：BR-DASH-004。
- 异常：REPLACE 无数据集必须追问；ADD/REMOVE/CLEAR 可复用；名称查不到报错。
- 输出：`DatasetContext{searchId,datasetName,source}`。
- 验收：Given “用数据集 test-agent 生成看板”，Then searchId 来自该数据集；Given 无数据集，Then 追问。
- 证据：`DashboardJsonComposerService.java:1180-1225`、`:1484-1530`。
- Python：保留优先级；LLM 失败不阻断。

### FR-DASH-003 批次与测试项解析

**P0 · [已实现] · [建议保持]**

- 用户故事：作为芯片测试人员，我希望看板只展示选中的批次/测试项。
- 触发/输入：searchId、图表类型、用户指令。
- 主流程：`stdfFileSearchInfo` 取 `body.details` 作为 lotInforIds；测试项图表或显式提测试项时 `analysisFilterTestItem`（size=10000）取 testItemIds/testNames/testItems；绑定 layout。
- 规则：BR-DASH-005/006。
- 异常：无 details 失败；无测试项失败提示。
- 输出：lotInforIds、testItemIds、testItemNames、testItems。
- 验收：Given 数据集 10 条明细，Then lotInforIds 10 条；Given 测试项图表，Then testItemIds 非空。
- 证据：`DashboardJsonComposerService.java:1535-1640`。
- Python：10,000 分页防内存；字段名与前端一致。

### FR-DASH-004 模板选择与布局

**P0 · [已实现] · [必须保持]**

- 用户故事：作为数据分析人员，我希望布局稳定、不重叠。
- 触发/输入：模板索引、目标类型。
- 主流程：加载 `dashboard/*.json` 建索引 → 取条目最多模板为基础 → 按类型选单图/组合 → 24 列、默认高 4、自动 reflow。
- 规则：BR-DASH-007。
- 异常：模板缺失启动报错；类型无模板跳过/追问。
- 输出：layout JSON。
- 验收：Given 22 类，Then 每类有模板；Given 多图，Then 不重叠且列宽 ≤24。
- 证据：`DashboardJsonComposerService.java:3286-3345`。
- Python：模板 JSON 直接复用；索引可重写但字段不变。

### FR-DASH-005 模板拼装与数据集绑定

**P0 · [已实现] · [必须保持]**

- 用户故事：作为数据分析人员，我希望每个图表正确加载数据。
- 触发/输入：模板、searchId、lotInforIds、测试项。
- 主流程：深拷贝基础 layout → 写 dashboardName/pageAllData.dashboardName → 绑 searchId/lotInforIds → 需要时绑 testIds/testItemIds/testNames/testItems/allTestIds → 递归覆盖 → 重置运行时 children。
- 规则：BR-DASH-008。
- 异常：searchId 无效失败；lotInforIds 空失败；模板漏字段静默不绑定（建议加校验）。
- 输出：完整 dashboard JSON + layout JSON。
- 验收：Given 10 图，Then 每节点带 searchId；Given 测试项图，Then testItemIds 已写。
- 证据：`DashboardJsonComposerService.java:776-828`、`:2392-2453`。
- Python：dict 深拷贝；递归覆盖防漏；加 schema 校验。

### FR-DASH-006 图表参数调整

**P1 · [已实现] · [建议保持]**

- 用户故事：作为良率工程师，我希望“按晶圆分组/标题改成 X”只改指定图表。
- 触发/输入：用户指令、目标类型、字段别名。
- 主流程：识别标题/显示隐藏/图宽/表宽/分组/分图 → 解析赋值/切换/维度 → 无法识别记 unresolved → 写回 options/styleConfig/formData。
- 规则：BR-DASH-014。
- 异常：有意图无指令返回澄清；未识别字段忽略不破坏模板；只改点名图表。
- 输出：更新 layout。
- 验收：Given “按晶圆分组”，Then groupByFields=[WAFER_ID]；Given “标题=X”，Then options.title 改；Given “隐藏标题”，Then showTitle=false。
- 证据：`DashboardChartParameterService.java:151-223`、`:789-858`。
- Python：关键词/别名可配置；作用域限制。

### FR-DASH-007 保存 / 更新看板

**P0 · [已实现] · [必须保持]**

- 用户故事：作为数据分析人员，我希望看板保存到系统并可继续修改。
- 触发/输入：dashboardName、layout、dashboardType、exePlan、thumbnail、valid。
- 主流程：判断新建/更新（会话 dashboardId 且 scope 非 NEW，或明确改当前）→ 更新前查 detail 补齐 → save/update → 解析 200/0 与 ID。
- 规则：BR-DASH-010、BR-DASH-015。
- 异常：detail 失败回退新建；重名下游报错；保存失败返回文本错误。
- 输出：`DashboardSaveResult{dashboardId,dashboardName,message}`。
- 验收：Given 新建，Then save 返回新 ID；Given 改当前，Then update 且 ID 不变。
- 证据：`DashboardJsonComposerService.java:2932-3151`。
- Python：写接口不重试；layout 传内层字符串；更新保留 exePlan/thumbnail/type/valid。

### FR-DASH-008 上传 JSON 与返回下载/预览

**P1 · [已实现] · [建议保持]**

- 用户故事：作为数据分析人员，我希望拿到 JSON 文件和预览链接。
- 触发/输入：dashboard JSON、sessionId、图表列表、保存结果。
- 主流程：生成文件名 `dashboard-<session18>-<count>charts-<ts>.json` → 上传 agent-export/本地兜底 → 生成预览 URL → 返回 FILE 元信息。
- 规则：BR-DASH-009/014。
- 异常：MinIO 不可用本地；无 ID 不生成预览。
- 输出：`{responseType:FILE,apiName,sessionId,operation,storageType,fileName,contentType,size,dashboardSaveApi,dashboardName,dashboardId?,pageKey?,previewUrl?,searchId?,datasetName?,testItemIds?,chartCount,selectedCharts,message}`。
- 验收：Given 保存成功，Then downloadUrl+previewUrl；Given MinIO 不可用，Then storageType=LOCAL。
- 证据：`DashboardJsonComposerService.java:2775-2823`。
- Python：预签名 24h；文件名防穿越。

### FR-DASH-009 澄清与待补全任务

**P1 · [已实现] · [建议保持]**

- 用户故事：作为业务用户，我希望信息不足时先问清楚。
- 触发/输入：看板意图成立但信息不足。
- 主流程：当前有看板且 scope 不明确问“加入当前/新建”；数据集缺失问名称/ID；参数意图无法落地要求说明字段/取值；保存待补全 15 分钟。
- 规则：BR-DASH-011/012。
- 异常：待补全过期按新指令；用户回复“加入当前/新建”合并原任务。
- 输出：`responseType=TEXT` + message + currentCharts/supportedCharts。
- 验收：Given 当前有看板且“再加一个图”，Then 二选一澄清；Given 回复“加入当前”，Then 原看板追加。
- 证据：`DashboardJsonComposerService.java:1080-1115`。
- Python：待补全可过期；澄清结构化。

### FR-DASH-010 会话看板状态

**P1 · [已实现] · [可重新设计]**

- 用户故事：作为数据分析人员，我希望“再改刚才那个看板”能被识别。
- 触发/输入：生成成功后写 selectedTypes/searchId/datasetName/dashboardId/layout；后续看板指令。
- 主流程：写状态；后续优先从 layout 推导当前图表；6 小时无访问过期。
- 规则：BR-DASH-013。
- 异常：过期按新任务；layout 与 selectedTypes 不一致以 layout 为准。
- 输出：`SessionDashboardState`。
- 验收：Given 已生成看板 A，When “再加一个图”，Then 识别当前图表；Given 过期，Then 不报错按新任务。
- 证据：`SessionDashboardStateStore.java:21-24`。
- Python：可用 Redis；TTL 6h；layout 为准。

### FR-DASH-011 看板写接口安全边界

**P0 · [部分实现] · [必须保持]**

- 用户故事：作为平台方，我希望模型不能绕过看板工作流直接写。
- 触发/输入：模型调用 `callHttpApi`。
- 主流程：API 目录把 `sysDashboardSave/Update` 标 `operationType=WRITE`、`workflowOnly=true`、`workflowName=generateDashboardJsonFile`；`callHttpApi` 命中即拒绝。
- 规则：BR-DASH-015、BR-QUERY-005。
- 异常：工作流内部调用不受影响（走 DownstreamApiInvoker）。
- 输出：拒绝响应或正常工作流。
- 验收：Given 模型直接调 `sysDashboardSave`，Then 拒绝；Given 看板工作流，Then 正常保存。
- 证据：`default-apis.json`、`ApiToolService.java:368-387`。
- Python：工具 dispatcher 硬拦截。
## 4.7 G · 文件导出

### FR-EXPORT-001 通用下游文件导出

**P0 · [已实现] · [必须保持]**

- 用户故事：作为数据分析人员，我希望查询结果能导出成文件并下载。
- 触发/输入：`callHttpApi` 下游返回二进制/附件。
- 主流程：判断二进制 → 规范化文件名 → 写 MinIO `agent-export`（失败本地）→ 生成预签名 URL → 返回 FILE 元信息。
- 规则：BR-EXPORT-001/002/003/005/010。
- 异常：文件空报错；MinIO 不可用本地；预签名过期需重新导出。
- 输出：`{responseType:FILE,apiName,status,storageType,fileName,contentType,size,downloadUrl,bucket?,objectKey?,localPath?}`。
- 验收：Given 下游 xlsx，Then FILE + 可下载 URL；Given MinIO 不可用，Then storageType=LOCAL。
- 证据：`DownstreamApiInvoker.java:504-545`、`DownstreamFileStorageService.java:79-194`。
- Python：httpx 读 bytes；boto3/minio 写；预签名 24h。

### FR-EXPORT-002 良率 Excel 导出

**P1 · [已实现] · [建议保持]**

- 用户故事：作为良率工程师，我希望导出良率统计 Excel。
- 触发/输入：模型选择 `yieldExport`；`type=yield` 固定，`binType` 必填，`searchId` 可选。
- 主流程：路由选中 → 固定值补 type → 校验 binType → 调用下游 → 文件响应。
- 规则：BR-EXPORT-009。
- 异常：缺 binType 报缺参；下游返回 JSON 错误按文本处理。
- 输出：文件响应。
- 验收：Given binType=1，Then Excel 下载链接；Given 缺 binType，Then 参数错误。
- 证据：`default-apis.json`（yieldExport）。
- Python：固定值/必填放 API 定义。

### FR-EXPORT-003 看板 JSON 下载

**P1 · [已实现] · [建议保持]**

- 用户故事：作为数据分析人员，我希望拿到看板 JSON。
- 触发/输入：看板生成成功。
- 主流程：复用 FR-DASH-008；上传 JSON → FILE + downloadUrl + previewUrl。
- 规则：BR-EXPORT-010、BR-DASH-009。
- 异常：看板保存失败不返回文件。
- 输出：文件响应。
- 验收：Given 看板生成成功，Then JSON 下载；Given 保存失败，Then 文本错误。
- 证据：`DashboardJsonComposerService.java:2775-2823`。
- Python：复用通用文件存储；文件名一致。

### FR-EXPORT-004 看板 PPT 导出

**P2 · [缺失] · [待实现]**

- 用户故事：作为数据分析人员，我希望把看板导出成 PPT。
- 触发/输入：`exportDashboardPpt(userInstruction, exportOptions)`；dashboardName/id、templateName、useDefaultTemplate、pages[].layoutType、imagesPerSlide、includeRemainingComponents、componentScope。
- 主流程：解析看板详情/组件 → 默认导出全部 → 九宫格 `IMAGE_9_GRID`/9；单图 `IMAGE_SINGLE`/1；组件名/类型映射 componentId → 生成 PPT → 上传 → 返回 FILE。
- 规则：BR-EXPORT-011。
- 异常：模板存储缺失返回 `PPT_TEMPLATE_STORAGE_MISSING`，不重试；用户不知道组件 ID 不反问。
- 输出：PPT 文件响应。
- 验收：Given 九宫格，Then 每页 9 图；Given 单图，Then 每页 1 图；Given 模板缺失，Then 明确错误。
- 证据：`agent-system.txt:14`、`AgentChatService.java:432-447`。
- Python：python-pptx；布局/模板规则按产品提供；不要把“九宫格”当模板名。

### FR-EXPORT-005 本地文件下载

**P1 · [已实现] · [必须保持]**

- 用户故事：作为用户/运维，我希望 MinIO 不可用时仍能下载。
- 触发/输入：`GET /api/agent/files/local?day=yyyyMMdd&name=<fileName>`。
- 主流程：校验 day 8 位数字 → name 不含 `..`/`/`/`\` → 规范化路径仍在 day 目录 → 读取返回。
- 规则：BR-EXPORT-004/006。
- 异常：day 格式错/name 非法/文件不存在 → 404。
- 输出：文件流，`Content-Disposition: inline`。
- 验收：Given 合法 day/name，Then 返回文件；Given `name=../../etc/passwd`，Then 404。
- 证据：`AgentController.java:654-668`、`DownstreamFileStorageService.java:203-225`。
- Python：`Path.resolve()` 校验父目录；防穿越。

### FR-EXPORT-006 导出保留与清理

**P2 · [部分实现] · [建议保持]**

- 用户故事：作为运维，我希望导出文件不无限增长。
- 触发/输入：定时任务；保留 3 天、清理开关、cron。
- 主流程：计算 cutoff → 删除 MinIO `exports/` 过期对象 → 删除本地过期文件 → 返回删除数。
- 规则：BR-EXPORT-007/008。
- 异常：旧实现 `@Scheduled` 被注释；Python 版必须实际调度。
- 输出：删除数量日志。
- 验收：Given 任务调度，Then 超过 3 天文件被删除；Given MinIO 不可用，Then 只清本地。
- 证据：`ExportFileCleanupJob.java:29-41`。
- Python：APScheduler/Celery beat 每天 03:00；多实例加锁。

## 4.8 H · 术语库

### FR-TERM-001 预设术语与规则加载

**P1 · [已实现] · [建议保持]**

- 用户故事：作为知识库维护者，我希望启动即有基础术语/规则。
- 触发/输入：应用启动；`terms/*.json`、`term-rules/*.json`。
- 主流程：初始化表 → 加载术语 upsert PRESET/0.85 → 加载规则 upsert+编译 → 失败只记录不阻塞。
- 规则：BR-TERM-001/003/005。
- 异常：格式错误日志报错继续；空文件 0 条。
- 输出：加载条数/规则数。
- 验收：Given 默认术语，Then `yms→YMS系统`；Given 默认规则，Then 3 条生效。
- 证据：`TermService.java:86-100`。
- Python：启动钩子加载 JSON；表可重建。

### FR-TERM-002 消息归一与术语表注入

**P0 · [已实现] · [必须保持]**

- 用户故事：作为设备管理人员，我希望“机台/设备”按标准术语理解。
- 触发/输入：对话准备；用户消息 + 术语库。
- 主流程：整句子串匹配（最长别名优先）→ token 匹配 → markUsed → 替换 → 生成术语表。
- 规则：BR-TERM-002/009/010。
- 异常：无命中返回原消息；Redis 不可用回源 DB；术语表超 12 条/1200 截断。
- 输出：`EnrichedMessage{originalMessage,normalizedMessage,glossaryPrompt,mappings}`。
- 验收：Given `yield→良率`，Then 归一化含“良率”；Given 20 命中，Then 术语表 ≤12。
- 证据：`TermService.java:230-289`。
- Python：保留整句匹配；不要只靠分词。

### FR-TERM-003 对话学习

**P1 · [部分实现] · [建议保持]**

- 用户故事：作为业务用户，我希望“以后把 yield 叫做良率”被记住。
- 触发/输入：`POST /api/agent/terms/learn?message=...`；sessionId 可选。
- 主流程：启用正则抽取 → 去重/去自映射 → 最多 2 条 → upsert USER_CORRECTION/0.95 → 写日志/缓存。
- 规则：BR-TERM-006/007/008。
- 异常：无命中 0 条；别名=标准词跳过；不接主链路。
- 输出：`{success,learned,items}`。
- 验收：Given “以后把 yield 叫做良率”，Then 学到 1 条；Given 3 个修正，Then 最多 2 条。
- 证据：`TermService.java:192-221`。
- Python：正则复用；中文边界；学习后写缓存。

### FR-TERM-004 手工术语维护

**P1 · [已实现] · [建议保持]**

- 用户故事：作为术语维护者，我希望手工/批量导入术语。
- 触发/输入：`POST /terms/upsert`、`POST /terms/batch-upsert`；alias/canonical ≤128，description ≤512。
- 主流程：规范化 → upsert MANUAL/0.99 → 写缓存。
- 规则：BR-TERM-002/012。
- 异常：空/超长 400；批量空项跳过。
- 输出：`{success,activeTerms}` / `{success,updated,activeTerms}`。
- 验收：Given 合法术语，Then activeTerms 增加；Given alias 超 128，Then 400。
- 证据：`AgentController.java:605-649`。
- Python：Pydantic 校验；批量部分成功可观测。

### FR-TERM-005 术语规则引擎

**P1 · [已实现] · [建议保持]**

- 用户故事：作为维护者，我希望新增纠错表达不用改代码。
- 触发/输入：ruleName/strategy/pattern/priority/enabled。
- 主流程：读取启用规则 → 按优先级 → 编译正则 → 用于学习抽取；编译失败忽略记录。
- 规则：BR-TERM-005/006。
- 异常：非法正则忽略；空规则 0 条。
- 输出：可执行规则列表。
- 验收：Given 3 条默认规则，Then 识别“改成/指的是/以后叫做”；Given 非法正则，Then 其他规则生效。
- 证据：`TermService.java:534-547`。
- Python：注意 Python/Java 正则差异；保留优先级。

### FR-TERM-006 术语缓存

**P2 · [已实现] · [可重新设计]**

- 用户故事：作为平台方，我希望术语查询不总打 DB。
- 触发/输入：每次归一化；别名。
- 主流程：本地 Caffeine → Redis → DB；命中回填；未命中缓存 5 分钟。
- 规则：BR-TERM-011。
- 异常：Redis 不可用只用本地/DB；未命中短 TTL 防穿透。
- 输出：`TermRecord`。
- 验收：Given 已缓存，Then 不查 DB；Given Redis 宕机，Then 回源 DB。
- 证据：`TermService.java:60`、`:348-418`。
- Python：cachetools + Redis；key 前缀保持 `agent:term:alias:`。

### FR-TERM-007 热加载与统计

**P2 · [已实现] · [建议保持]**

- 用户故事：作为运维，我希望不发版更新术语/规则并查看数量。
- 触发/输入：`POST /terms/reload`、`/terms/rules/reload`、`GET /terms/stats`、`/terms/rules/stats`。
- 主流程：重读 JSON → upsert → 刷新规则 → 返回数量；失败保留旧配置。
- 规则：BR-OPS-009。
- 异常：文件错误返回 500，旧规则保留；并发加锁。
- 输出：`{success,loaded,loadedRules,activeTerms,activeRules}` 等。
- 验收：Given 新增术语，Then reload 后 activeTerms 增加；Given reload，Then 返回 loaded。
- 证据：`AgentController.java:569-600`。
- Python：原子替换；失败保留旧配置。

## 4.9 I · 运维与可观测

### FR-OPS-001 健康检查

**P1 · [已实现] · [必须保持]**

- 用户故事：作为运维，我希望容器能探活。
- 触发/输入：`GET /actuator/health`（兼容）；可选 `/health`。
- 主流程：返回健康状态/组件；缓存 5 秒；启用 liveness/readiness。
- 规则：BR-OPS-001。
- 异常：依赖不可用 health 可能 DOWN；需区分探针。
- 输出：健康 JSON。
- 验收：Given 服务启动，Then 200；Given 依赖异常，Then 组件状态可见。
- 证据：`application.yml:416-428`。
- Python：FastAPI health；保留 `/actuator/health` 兼容。

### FR-OPS-002 TraceId 与日志

**P1 · [已实现] · [建议保持]**

- 用户故事：作为开发/运维，我希望一次请求日志可串。
- 触发/输入：所有请求/异步任务；`X-Trace-Id` 等。
- 主流程：解析/生成 traceId → MDC/contextvars → 响应头 → 异步透传 → 结束清理 → >1000ms WARN。
- 规则：BR-OPS-002/003/004。
- 异常：头缺失生成；线程复用必须清理。
- 输出：日志、`X-Trace-Id`。
- 验收：Given 不传 traceId，Then 响应头有；Given 异步任务，Then 同一 traceId。
- 证据：`TraceIdFilter.java:28-100`、`logback-spring.xml:8`。
- Python：contextvars + logging filter；httpx 注入。

### FR-OPS-003 API 目录热加载

**P1 · [已实现] · [建议保持]**

- 用户故事：作为运维，我希望不发版新增/停用接口。
- 触发/输入：启动/`POST /apis/reload`；`apis/*.json`。
- 主流程：读取匹配文件 → 校验 → 按名称去重 → 原子替换 → 返回数量。
- 规则：BR-OPS-008。
- 异常：重复名称忽略后者；非法文件启动/reload 失败；禁用 API 默认不可见/不可调。
- 输出：`{success,apiCount}` / `{apiCount}`。
- 验收：Given 新增文件，Then apiCount 增加；Given 重复名称，Then 只保留一个。
- 证据：`ApiCatalogService.java:59-93`。
- Python：JSON 复用；原子替换；校验必填。

### FR-OPS-004 RAG 索引重建与统计

**P1 · [已实现] · [必须保持]**

- 用户故事：作为运维，我希望文档更新后重建索引并查看分段。
- 触发/输入：`POST /rag/reindex`、`GET /rag/stats`、`GET /rag/retrieve?query=`。
- 主流程：见 FR-RAG-002/011。
- 规则：BR-OPS-010。
- 异常：重建失败 500；空 query 返回空。
- 输出：`{success,segments}`、`{segments}`、`{query,hitCount,hits}`。
- 验收：Given 文档更新，Then segments 变化；Given query，Then 返回命中。
- 证据：`AgentController.java:511-547`。
- Python：签名幂等；避免并发重建。

### FR-OPS-005 调试页

**P2 · [已实现] · [可重新设计]**

- 用户故事：作为开发/实施，我希望页面联调对话/刷新知识库/看统计。
- 触发/输入：`agent-lab.html`；服务地址、token、sessionId、消息。
- 主流程：页面调用 `/chat/stream`、`/rag/reindex`、`/rag/stats`。
- 规则：BR-OPS-011。
- 异常：无鉴权；仅内网；生产可关闭。
- 输出：静态 HTML。
- 验收：Given 打开页面，Then 可新建会话/发送；Given 刷新知识库，Then 调 reindex。
- 证据：`agent-lab.html`。
- Python：独立调试页；生产关闭或加网络限制。

### FR-OPS-006 线程池与优雅停机

**P1 · [已实现] · [可重新设计]**

- 用户故事：作为运维，我希望重启时在途请求尽量完成。
- 触发/输入：停止信号；服务运行中。
- 主流程：停止接收新请求 → 等待在途 → 最长 20 秒 → 关闭。
- 规则：BR-OPS-005/006。
- 异常：超时强制关闭；线程池满 CallerRuns。
- 输出：停机日志。
- 验收：Given 正在流式回答，When 停止，Then 尽量完成；Given 超 20 秒，Then 强制退出。
- 证据：`application.yml:16-32`、`AsyncExecutionConfig.java:21-64`。
- Python：ASGI lifespan shutdown；总超时。

### FR-OPS-007 安全边界与部署

**P0 · [部分实现] · [必须保持]**

- 用户故事：作为平台方，我希望在无鉴权前提下通过网络隔离控制访问。
- 触发/输入：任意请求；部署环境。
- 主流程：服务只监听 127.0.0.1:18080；Nginx 443 反代；安全组只放通办公网/VPN；管理端点仅管理员 CIDR；Authorization 仅透传下游。
- 规则：BR-OPS-012/013/014。
- 异常：无鉴权；任何能访问 18080 的人可调用全部端点；明文凭证风险；多实例状态串台。
- 输出：无；部署约束。
- 验收：Given 内网可访问，When 不带 token 调 `/apis/stats`，Then 200；Given 服务对公网开放且无鉴权，Then 不可接受。
- 证据：`pom.xml`、`AgentController.java:1120-1129`。
- Python：不实现登录；监听 127.0.0.1；部署文档写清安全组。

### FR-OPS-008 定时任务与调度

**P2 · [部分实现] · [建议保持]**

- 用户故事：作为运维，我希望清理/索引任务按计划执行。
- 触发/输入：调度器；cron 配置。
- 主流程：`@EnableScheduling` 等价能力；导出清理每天 03:00；其他任务逐项。
- 规则：BR-OPS-015。
- 异常：任务异常记录不阻塞；多实例需分布式锁。
- 输出：任务日志。
- 验收：Given 清理任务启用，Then 每天 03:00 执行；Given 多实例，Then 不重复执行。
- 证据：`AgentApplication.java:24`、`ExportFileCleanupJob.java:32`。
- Python：APScheduler/Celery beat；多实例加锁。
# 5. 业务规则汇总

> 104 条 BR 的规范化取值。实现时以本表为准；FR 中的 BR 引用均指向本表。

## 5.1 对话与路由

| ID | 规则 | 取值 |
|---|---|---|
| BR-CHAT-001 | 消息长度 | 1–4000 字符 |
| BR-CHAT-002 | 会话 ID | 可选，≤64；空则 UUID |
| BR-CHAT-003 | 对话记忆 | 每轮清空；窗口 40；Redis 7 天 |
| BR-CHAT-004 | SSE 事件 | status/thinking/session/tool_call/tool_done/delta/done/error |
| BR-CHAT-005 | 错误映射 | 400/404/405/415/502/500 + 固定 code |
| BR-CHAT-006 | 上下文头 | X-Trace-Id/X-Session-Id/X-User-Id/X-Tenant-Id 及别名 |
| BR-CHAT-007 | 响应模式 | DATA_ONLY/TEXT_ONLY/CHART_ONLY/TEXT_AND_CHART；本期 TEXT_ONLY |
| BR-ROUTE-001 | 短路顺序 | 续问 → 单轮 STDF → 看板 → 通用 |
| BR-ROUTE-002 | 续问阈值 | 启发式 0.86；冲突 LLM 0.70；工作流 0.70 |
| BR-ROUTE-003 | 看板意图 | 关键词 + LLM ≥0.55 |
| BR-ROUTE-004 | API 路由 | 召回 5/5；有 LLM：recall*0.30+llm*0.55+coverage*0.15；无 LLM：recall*0.70+coverage*0.30；高置信 0.72 + margin 0.08 |
| BR-ROUTE-005 | 决策门控 | 工具 0.78；知识 0.68；混合 0.62/0.58；强工具 +0.22；知识 +0.15；实时 +0.10；高置信 +0.12；无缺参 +0.08；缺参 −0.05 |
| BR-ROUTE-006 | 时间范围 | LLM ≥0.60；规则兜底本月/今年 X 月 |
| BR-ROUTE-007 | Prompt 预算 | 总 16,000；问题 1,800；归一化 1,600；术语 1,200；时间 500；候选 1,800；路由 1,800；策略 900 |
| BR-ROUTE-008 | PPT 路由 | 强制 TOOL、narrowToolScope、跳过 API 目录 |
| BR-ROUTE-009 | 工具范围 | FULL / EXECUTION_ONLY |
| BR-ROUTE-010 | RAG 证据 | LLM 判 RAG 时至少 1 命中且置信度 ≥0.35 |

## 5.2 查询

| ID | 规则 | 取值 |
|---|---|---|
| BR-QUERY-001 | 下游超时 | 连接 3s；读 10s；连接请求 1.5s；池 200/100；TTL 30s |
| BR-QUERY-002 | 下游韧性 | 舱壁 120；重试 2/200ms；熔断窗口 20/50%/10s |
| BR-QUERY-003 | 下游鉴权 | Authorization 必传；透传 X-* |
| BR-QUERY-004 | 参数校验 | PATH/QUERY/BODY；fixed/default/required/type/strict |
| BR-QUERY-005 | 受控写接口 | workflowOnly 拒绝直接调用 |
| BR-QUERY-006 | 文件响应 | FILE + downloadUrl；本地兜底 |
| BR-QUERY-007 | 结果压缩 | 12k；20 字段；5 数组项；600 字符串；深度 4 |
| BR-QUERY-008 | 工具预览 | 2,000 字符 |
| BR-QUERY-009 | 下游错误 | 502 DOWNSTREAM_ERROR |

## 5.3 RAG

| ID | 规则 | 取值 |
|---|---|---|
| BR-RAG-001 | 知识源 | 桶 knowledge；≤10,000 对象；≤100MB |
| BR-RAG-002 | 支持格式 | txt/md/csv/json/log/pdf/doc/docx/xls/xlsx/ppt/pptx/rtf/html/xml/jpg/jpeg/png/bmp/gif/tif/tiff |
| BR-RAG-003 | 解析 | ≤20 万字符；超时 600s；线程 4；OCR 默认关 |
| BR-RAG-004 | 清洗 | 折叠空白、去页眉页脚/页码/版权；符号 >0.65 或替换字符 >0.2 丢弃 |
| BR-RAG-005 | 分块 | 文本 500/80；表格 180–320/0；图片 120–260/0；合并上限 520 |
| BR-RAG-006 | 质量过滤 | 文本 <6、表格 <4、图片 <8 有效字符丢弃 |
| BR-RAG-007 | 向量 | bge-small-zh-v1.5 512 维；批量 64；ivfflat cosine lists=100；GIN 全文 |
| BR-RAG-008 | 召回 | 向量 50；词法 50；最低分 0.42；低分保留 top1 |
| BR-RAG-009 | RRF | k=60；权重 1.0/1.0；归一化 [0,1] |
| BR-RAG-010 | 重排 | 候选 20；LLM 12；权重 0.70；最低置信 0.25 |
| BR-RAG-011 | 上下文 | top6；4,200 字符；带 source/blockType/pageNo/locator/score 头 |
| BR-RAG-012 | 置信度 | 无 LLM：top*0.75+margin*0.25；单条 score*0.9；有 LLM：前 3 条加权 |
| BR-RAG-013 | 引用 | 有工具不展示；≤3 条；RAG 置信 <0.60 走兜底；按 source+chunk 去重 |
| BR-RAG-014 | 索引幂等 | 源签名不变跳过；按 source 增量；空源默认保留 |

## 5.4 数据集

| ID | 规则 | 取值 |
|---|---|---|
| BR-DATASET-001 | 名称 | 必填；去引号；空 → NEEDS_CONFIRMATION |
| BR-DATASET-002 | 查询条件 | 显式优先；否则会话+路由；剥分页；空 → NEEDS_CONFIRMATION |
| BR-DATASET-003 | 同名 | 查 stdfFileSearchList；有 id 更新，否则新建 |
| BR-DATASET-004 | 全量 | 1000/页 × 500 页；拉不全失败 |
| BR-DATASET-005 | 保存载荷 | `{id?,searchPoolName,dataFrom:"SYS",details}` |
| BR-DATASET-006 | 幂等 | workflowName+sessionId+datasetName+规范化参数；TTL 2h |
| BR-DATASET-007 | 状态 | SUCCESS/NEEDS_CONFIRMATION/ERROR |
| BR-DATASET-008 | 合并 | 追加词→并集；替换词→覆盖；删除词→删除 |
| BR-DATASET-009 | 单轮接管 | STDF 候选分 ≥ max(0.55, 选中分−0.10) |
| BR-DATASET-010 | 写重试 | 不自动重试 |

## 5.5 看板

| ID | 规则 | 取值 |
|---|---|---|
| BR-DASH-001 | 操作 | ADD/REMOVE/MODIFY/REPLACE/CLEAR |
| BR-DASH-002 | 作用域 | NEW/CURRENT/AUTO；NEW 非 CLEAR 转 REPLACE |
| BR-DASH-003 | 全图 | “全部图/完整看板/all”；REPLACE+dashboard 默认全部 |
| BR-DASH-004 | 数据集顺序 | 显式 searchId → LLM ≥0.45 → 名称正则 → 会话 → 工具上下文 → 追问 |
| BR-DASH-005 | lotInforIds | stdfFileSearchInfo 的 body.details；空失败 |
| BR-DASH-006 | 测试项 | 测试项图或显式提测试项；analysisFilterTestItem size=10000 |
| BR-DASH-007 | 模板 | 23 文件/22 类；基础 layout 取条目最多；24 列；默认高 4；reflow |
| BR-DASH-008 | 绑定 | pageAllData.dataSet.searchId/lotInforIds；testIds/testItemIds/testNames/testItems/allTestIds 递归 |
| BR-DASH-009 | 命名 | 新建 `agent_<yyyyMMddHHmmssSSS>`；文件名 `dashboard-<session18>-<count>charts-<ts>.json` |
| BR-DASH-010 | 保存/更新 | save/update；layout 内层字符串；valid=true；成功码 200/0 |
| BR-DASH-011 | 澄清 | 当前看板+scope 不明→二选一；参数意图无指令→要求说明 |
| BR-DASH-012 | 待补全 | 15 分钟 |
| BR-DASH-013 | 状态 | 6 小时；以 layout 推导图表 |
| BR-DASH-014 | 预览 | `${previewLayoutBaseUrl}/${id}?pageKey=designer-${id}&formName=${encoded}` |
| BR-DASH-015 | 写安全 | sysDashboardSave/Update 标 workflowOnly，workflowName=generateDashboardJsonFile |

## 5.6 导出

| ID | 规则 | 取值 |
|---|---|---|
| BR-EXPORT-001 | 桶 | EXPORT → agent-export；前缀 exports/ |
| BR-EXPORT-002 | 对象键 | `exports/yyyyMMdd/<api>-<ts>-<uuid8>-<file>` |
| BR-EXPORT-003 | 预签名 | min(604800, 86400) = 24h |
| BR-EXPORT-004 | 本地 | `${tmp}/agent-exports/yyyyMMdd/`；URL `/api/agent/files/local?day=&name=` |
| BR-EXPORT-005 | 文件名 | `\ / :` → `_`；无扩展名按 Content-Type 补 |
| BR-EXPORT-006 | 本地安全 | day 8 位数字；name 不含 `..`/`/`/`\`；规范化在 day 目录 |
| BR-EXPORT-007 | 保留 | 3 天；每天 03:00 清理 |
| BR-EXPORT-008 | 调度 | 旧实现未调度；Python 必须调度 |
| BR-EXPORT-009 | 良率 Excel | type=yield；binType 必填；searchId 可选 |
| BR-EXPORT-010 | 文件响应 | responseType=FILE + 元信息 |
| BR-EXPORT-011 | PPT | 默认模板；九宫格 IMAGE_9_GRID/9；单图 IMAGE_SINGLE/1；组件自动映射；模板缺失不重试 |

## 5.7 术语

| ID | 规则 | 取值 |
|---|---|---|
| BR-TERM-001 | 来源 | terms/*.json；term-rules/*.json |
| BR-TERM-002 | 别名规范化 | trim、压缩空白、lower；标准词保留大小写 |
| BR-TERM-003 | 术语表 | alias unique、canonical、description、source_type、confidence、hit_count、active |
| BR-TERM-004 | 修正日志 | session_id、alias、canonical、message、strategy |
| BR-TERM-005 | 规则表 | rule_name unique、strategy、expression、priority、enabled、description、source_type |
| BR-TERM-006 | 策略 | replaceVerb/defineVerb/futureVerb |
| BR-TERM-007 | 学习上限 | 2 条/消息 |
| BR-TERM-008 | 学习写入 | USER_CORRECTION/0.95；写日志/缓存 |
| BR-TERM-009 | 归一上限 | 30 token；长度 2–32；术语表 12 条/1,200 字符 |
| BR-TERM-010 | 匹配顺序 | 整句子串按别名长度倒序；再 token |
| BR-TERM-011 | 缓存 | 本地 10k/30 分钟；Redis 12 小时；未命中 5 分钟 |
| BR-TERM-012 | 手工 | MANUAL/0.99；alias/canonical ≤128；description ≤512 |
| BR-TERM-013 | 自动学习 | 仅 `/terms/learn`；不接主链路 |

## 5.8 运维

| ID | 规则 | 取值 |
|---|---|---|
| BR-OPS-001 | 健康 | 仅 health；details/components；5s 缓存；probes |
| BR-OPS-002 | Trace | X-Trace-Id 等；响应回写 |
| BR-OPS-003 | 慢请求 | >1,000ms WARN |
| BR-OPS-004 | 日志 | traceId/sessionId/userId/tenantId；100MB；30/90 天 |
| BR-OPS-005 | 线程池 | stream 队列 800；prepare 队列 1200；CallerRuns；MDC |
| BR-OPS-006 | 停机 | graceful；20s；Tomcat 300 |
| BR-OPS-007 | 压缩 | ≥2KB；JSON/XML/HTML/文本/CSS/JS |
| BR-OPS-008 | API 热加载 | `/apis/reload`；重复名称忽略 |
| BR-OPS-009 | 术语热加载 | `/terms/reload`、`/terms/rules/reload` |
| BR-OPS-010 | RAG 运维 | reindex/stats/retrieve |
| BR-OPS-011 | 调试页 | agent-lab；无鉴权；仅内网 |
| BR-OPS-012 | 鉴权 | 无网关/本地鉴权；网络隔离 |
| BR-OPS-013 | 状态 | 5 个进程内 Store；单实例 |
| BR-OPS-014 | 部署 | Java 21 参考；Python 3.11+；端口 18080；堆参考 1.5–3GB |
| BR-OPS-015 | 调度 | 导出清理 03:00；多实例加锁 |

---

# 6. 数据需求

## 6.1 实体与生命周期

| 实体 | 存储 | TTL/保留 | 说明 |
|---|---|---|---|
| ChatMessage | Redis | 7 天；窗口 40 | 每轮清空 |
| ToolCallRecord | 进程内 | 6 小时；响应 ≤2MB | 续问/看板上下文 |
| SessionTaskState | 进程内 | 6 小时 | 续问 |
| SessionChartContext | 进程内 | 6 小时 | 最近工具调用 |
| SessionDashboardState | 进程内 | 6 小时 | 当前看板 |
| PendingDashboardTask | 进程内 | 15 分钟 | 待补全 |
| WorkflowOperation | 进程内/Redis | 2 小时 | 幂等 |
| ApiDefinition | JSON/内存 | 启动加载；可热加载 | 12 个 |
| Term/TermRule | PostgreSQL+Redis | 缓存 12 小时 | 术语 |
| RAG Segment | PostgreSQL+MinIO | 索引可重建 | 512 维 |
| Dataset | 下游 YMS | 下游管理 | 不本地存 |
| Dashboard | 下游 YMS+MinIO | 下游管理 | 不本地存 |
| ExportFile | MinIO/本地 | 3 天 | 可清理 |

## 6.2 数据迁移

- 不迁移现有数据。
- RAG 索引由 Python 版重建；MinIO 知识文档可复用。
- 术语/规则 JSON 可重新导入。
- 进程内/Redis 临时状态不迁移。

## 6.3 数据分类

| 类型 | 示例 | 要求 |
|---|---|---|
| 业务数据 | STDF、良率、测试项、看板、导出 | 不写入日志明文 |
| 凭证 | Authorization、DB/模型/MinIO 凭证 | 环境变量/密钥管理；不写文档 |
| 日志 | traceId、sessionId、userId、tenantId、查询摘要 | 脱敏；保留期按合规 |

---

# 7. 非功能需求

## 7.1 性能

| 项 | 目标/约束 |
|---|---|
| 首字时延 | 建议 P95 <5s；准备阶段并行 |
| 端到端 | 下游 10s、模型 60s；Python 版应设总超时 |
| 并发 | 参考 Tomcat 300、stream 池 ≤32、prepare 池 ≤48、下游舱壁 120 |
| 大查询 | 数据集 ≤50 万条；建议流式写入 |

## 7.2 可用性

- 下游舱壁/重试/熔断；写接口不重试。
- 模型失败回退规则；RAG 无命中不阻塞工具。
- 解析单文件失败跳过。
- 状态过期静默降级。

## 7.3 容量

| 项 | 值 |
|---|---|
| 知识对象 | 10,000 |
| 单文件 | 100MB / 20 万字符 |
| 解析超时 | 600s |
| 数据集 | 50 万条/次 |
| 状态 | 10,000/类 |
| 导出保留 | 3 天 |

## 7.4 安全

- 无应用鉴权；部署必须网络隔离（127.0.0.1 + Nginx + 安全组）。
- 不实现登录/权限；不保存凭证。
- 受控写接口 `workflowOnly`。
- 内部路由字段不得输出给用户。
- 日志不含凭证。

## 7.5 隐私与合规

- 日志含业务查询摘要，需脱敏与访问控制。
- 数据保留/审计/合规由业务/法务确认；开发阶段按“最小必要”处理。
- 不记录 Authorization、密码、Token。

## 7.6 可观测

- traceId/sessionId/userId/tenantId 全链路。
- 慢请求 >1,000ms WARN。
- 健康检查 `/actuator/health`（兼容）/`/health`。
- 建议补 Prometheus 指标与审计（P2）。

## 7.7 可维护

- Prompt 外置、版本化。
- API 目录/术语/规则热加载。
- 看板模板 22 类可扩展。
- 配置集中、环境变量覆盖。

## 7.8 兼容

- HTTP/SSE 契约兼容。
- Dashboard JSON 兼容。
- PostgreSQL/pgvector、Redis key、MinIO 路径兼容（若并行）。
- 模型/Embedding：DeepSeek + bge 512。

## 7.9 部署

- Python 3.11+；FastAPI/ASGI；端口 18080。
- 单实例；进程内状态。
- 本机回环 + Nginx 443 + 安全组白名单。
- 优雅停机 20 秒。

---

# 8. 验收与测试

## 8.1 契约测试

- 16 个端点：路径、方法、状态码、字段。
- 8 类 SSE：名称、payload、顺序。
- 10 个错误码：触发条件/结构。
- 12 个下游 API：参数、固定值、返回处理。

## 8.2 行为回归

| 用例集 | 数量 |
|---|---|
| 路由：12 API × 3 问法 | 36 |
| 续问：5 类短句 × 3 轮 | 15 |
| 数据集：新建/更新/幂等/失败 | 10 |
| 看板：22 类 × 1 | 22 |
| RAG：20 问 + 引用 | 20 |
| 术语：10 别名 | 10 |
| 导出：Excel/JSON/本地 | 6 |

## 8.3 故障注入

- 模型超时/5xx；
- 下游超时/5xx/熔断；
- MinIO/Redis 不可用；
- pgvector 维度不匹配；
- 模板缺失；
- 文件为空。

## 8.4 安全

- 无 token 调用统计端点（当前应 200）；
- 网络隔离验证；
- 路径穿越用例；
- 内部字段不出现在回答；
- 日志不含凭证。

## 8.5 Definition of Done

- [ ] 16 端点契约测试通过。
- [ ] 8 类 SSE 通过。
- [ ] 12 API 典型问法 top1/top3 达标。
- [ ] 数据集保存/更新/幂等/全量失败通过。
- [ ] 22 类看板生成/保存/更新/绑定正确。
- [ ] RAG 引用与术语归一通过。
- [ ] 错误码/错误结构通过。
- [ ] 下游超时/熔断/文件回退通过。
- [ ] 网络隔离与未授权访问验证。
- [ ] 日志含 traceId/sessionId/userId/tenantId。
- [ ] 性能基线记录。
- [ ] 运行手册与回滚方案。

---

# 9. 交付计划

## 9.1 P0（MVP）

A 对话、B 路由核心、C 查询、E 数据集核心、F 看板核心、H 最小术语、I 健康/日志/安全。

目标：查询 → 保存数据集 → 生成看板 全链路。

## 9.2 P1（完整产品）

RAG、完整术语、导出、单轮/续问保存、剩余路由与运维。

## 9.3 P2

PPT、OCR、响应模式、高级可观测、多实例/鉴权、性能优化。

## 9.4 里程碑（1.5 后端 + 0.5 QA，2026-12-28 起）

| 里程碑 | 日期 |
|---|---|
| M0 契约冻结 | 2026-12-28 – 2027-01-03 |
| M1 查询闭环 | 2027-01-04 – 2027-01-31 |
| M2 数据闭环 | 2027-02-01 – 2027-03-07 |
| M3 MVP 发布 | 2027-03-08 – 2027-04-11 |
| M4 知识闭环 | 2027-04-12 – 2027-05-16 |
| M5 完整产品 | 2027-05-17 – 2027-06-20 |
| M6 P2 | 2027-06-21 起 |

---

# 10. 追溯

| 模块 | FR 范围 | 关键证据 |
|---|---|---|
| A 对话 | FR-CHAT-001~008 | `AgentController.java`、`GlobalExceptionHandler.java` |
| B 路由 | FR-ROUTE-001~013 | `AgentChatService.java`、`ApiRoutingService.java` |
| C 查询 | FR-QUERY-001~009 | `ApiToolService.java`、`DownstreamApiInvoker.java` |
| D RAG | FR-RAG-001~011 | `RagService.java`、`PgVectorRagRepository.java` |
| E 数据集 | FR-DATASET-001~008 | `StdfDatasetWorkflowService.java` |
| F 看板 | FR-DASH-001~011 | `DashboardJsonComposerService.java` |
| G 导出 | FR-EXPORT-001~006 | `DownstreamFileStorageService.java` |
| H 术语 | FR-TERM-001~007 | `TermService.java`、`TermRepository.java` |
| I 运维 | FR-OPS-001~008 | `TraceIdFilter.java`、`AsyncExecutionConfig.java` |

详细证据见 `appendix-c-evidence.md`；需求详情见 `phase-3-batch-1/2/3`。

---

# 附录 A · 术语表（精简）

| 术语 | 含义 |
|---|---|
| STDF | 半导体测试标准数据格式 |
| YMS | 良率管理系统 |
| Lot / Wafer / Site | 批次/晶圆/测试站点 |
| Bin / SBin / HBin | 分箱/软 Bin/硬 Bin |
| Yield | 良率 |
| Test Item | 测试项 |
| Dataset | 数据集 |
| searchId | 数据集 ID |
| lotInforIds | 数据集中的 STDF 明细标识 |
| Dashboard | 看板 |
| RAG | 检索增强生成 |
| Embedding | 向量化 |
| RRF | 倒数排名融合 |
| SSE | Server-Sent Events |
| workflowOnly | 仅工作流可调用 |
| Term | 术语 |
| Prompt | 提示词 |

---

# 附录 B · Python 实现速查

| 能力 | 建议 |
|---|---|
| Web/SSE | FastAPI / Starlette |
| 参数校验 | Pydantic v2 |
| HTTP | httpx |
| LLM | OpenAI SDK / LangChain / 手写工具循环 |
| Embedding | sentence-transformers（bge-small-zh-v1.5） |
| 向量库 | psycopg + pgvector |
| 缓存 | cachetools / Redis |
| 对象存储 | boto3 / minio-py |
| 韧性 | tenacity + circuitbreaker |
| 解析 | PyMuPDF/python-docx/openpyxl/python-pptx |
| OCR | pytesseract |
| 调度 | APScheduler / Celery beat |
| 日志 | logging + contextvars |

---

# 附录 C · 决策记录（摘要）

| 决策 | 结果 |
|---|---|
| HTTP/SSE | 保持兼容 |
| 数据迁移 | 不迁移；RAG 重建 |
| 部署 | 单实例 |
| 鉴权 | 无网关/本地鉴权；网络隔离 |
| 模型 | DeepSeek + bge 512 |
| 写接口 | 不自动重试 |
| 数据集同名 | 自动更新 |
| 看板写接口 | workflowOnly，workflowName=generateDashboardJsonFile |
| PPT | P2 |
| OCR | Phase 1 关闭 |

---

**本文档为开发基线。实现以本文档为准；如与旧分析/附录冲突，以本文档为准。**

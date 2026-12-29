# 决策记录 · 2026-12-23（技术方案评审与 O-01~O-06）

> 项目：`yms-agent`
> 依据：`2155/dev/02-technical-design.md` v1.1、`2155/prd/FINAL-SRS-YMS-Agent-v1.0.md`
> 性质：开发侧技术评审与代理决策，不替代运维/安全对生产网络正式值的签字
> 状态：**已生效，开发按此执行**

---

## 1. 评审结论

2026-12-23 完成《yms-agent 技术方案》v1.0 评审，结论：

1. 技术选型、模块划分、契约实现、关键流程、数据模型、测试策略、迭代顺序通过，作为开发基线。
2. 第 17.2 节 6 项待定项全部决策，编号沿用 O-01~O-06，决策批次 D-07。
3. 相关文档同步更新，版本升至 v1.1。
4. 以下事项不再阻塞编码：O-01~O-06 均有明确执行口径；生产正式值由运维在上线前替换，不改变开发实现。

评审范围与结论：

| 评审项 | 结论 | 备注 |
|---|---|---|
| 技术栈 | 通过 | FastAPI/Uvicorn、httpx、OpenAI SDK、SQLAlchemy async、pgvector、boto3、sentence-transformers、APScheduler |
| 工程结构 | 通过 | 单仓 `yms-agent`，按业务模块分层，不照搬 Java 包名 |
| 契约实现 | 通过 | 16 端点、8 类 SSE、10 错误码、12 下游 API、Dashboard JSON |
| 对话编排 | 通过 | 三级短路顺序固定；写接口不建立续问状态 |
| 路由与门控 | 通过 | 主公式/阈值按 SRS；加分项为可校准初始值 |
| 工具层 | 通过 | 手写 ToolLoop；流式优先，异常降级两阶段；workflowOnly 硬拦截 |
| RAG | 通过 | 本地 bge 512；pg_trgm + n-gram；三路召回 + RRF + LLM 重排 |
| 数据集 | 通过 | 全量分页；同名更新；Redis 幂等；20 万条 spool 阈值 |
| 看板 | 通过 | 模板复用；24 列；保存/更新；JSON 下载；PPT 为 P2 |
| 导出 | 通过 | MinIO 优先，本地兜底；3 天清理；本地下载防穿越 |
| 术语 | 通过 | 整句最长别名优先；缓存；学习上限 2 条 |
| 运维与安全 | 通过 | 回环监听、Nginx、安全组；无应用鉴权 |
| 测试与迭代 | 通过 | IN-01~IN-08；每轮附人工验证清单 |

---

## 2. 决策 D-07（O-01~O-06）

### O-01 MinIO 预签名 URL 对外方式

**决策**：采用独立域名 `https://minio.<DOMAIN>`，Nginx 反代到 `127.0.0.1:9000`；应用配置 `MINIO_PUBLIC_ENDPOINT=https://minio.<DOMAIN>`。

**理由**：

- 用户浏览器无法访问 `127.0.0.1:9000`，预签名 URL 必须是对外可达地址。
- 独立域名与主站隔离，MinIO 端口不直接暴露。
- 24 小时预签名符合 SRS，无需应用代理大文件。

**执行要求**：

1. Nginx 增加 `minio.<DOMAIN>` server 块；仅放通办公网/VPN。
2. 证书 SAN 必须包含 `minio.<DOMAIN>`。
3. 预签名 `Host` 与 `MINIO_PUBLIC_ENDPOINT` 一致，否则验签 403。
4. 本地/无域名环境：`MINIO_PUBLIC_ENDPOINT` 留空，回退 `http://127.0.0.1:9000`，下载走 `/api/agent/files/local`。
5. 不开放 MinIO 匿名访问。

**影响**：IN-06 前完成 Nginx 片段；环境手册 4.5/4.9/5.1 已更新。

### O-02 PPT 模板资产

**决策**：PPT 保持 P2；模板按 MinIO `agent-export/templates/ppt/`（或本地 `assets/templates/ppt/`）交付；缺失时返回 `PPT_TEMPLATE_STORAGE_MISSING`，不重试。

**理由**：

- SRS 明确 PPT 为 P2，不阻塞 P0/P1。
- 模板属于产品资产，不能由开发臆造。
- 先把接口和错误处理做好，模板到位即可联调。

**执行要求**：

1. IN-01~IN-07 不实现 PPT 生成。
2. IN-08 前向产品确认模板文件与命名。
3. 模板缺失路径必须返回明确错误，不返回空文件或 500。
4. “九宫格/单图”是布局，不是模板名；按 BR-EXPORT-011 执行。

**影响**：IN-08；SRS FR-EXPORT-004 不变。

### O-03 中文词法通道

**决策**：Phase 1 使用 `pg_trgm` + 中文 2–4 字 n-gram；不要求安装 `zhparser`；保留后续切换能力。

**理由**：

- 不增加 PostgreSQL 扩展安装门槛，现场可落地。
- 中文查询以短词为主，trigram/n-gram 足以支撑关键词召回。
- 向量通道承担语义召回，词法通道只做补充。

**执行要求**：

1. 迁移必须 `CREATE EXTENSION pg_trgm` 并建 `gin_trgm_ops` 索引。
2. 查询不依赖 `to_tsvector('chinese', ...)`。
3. 关键词通道从查询提取 2–4 字 n-gram，按命中数与位置排序。
4. 回归集覆盖至少 10 个中文关键词问题。
5. 如现场后续安装 `zhparser`，只增加索引/查询分支，不改表结构。

**影响**：IN-04；环境手册 2.5 已增加 `pg_trgm` 初始化与验收。

### O-04 50 万数据集内存策略

**决策**：20 万条以下内存聚合；达到 20 万条切换临时 NDJSON 流式组装；阈值可配 `DATASET_SPOOL_THRESHOLD=200000`。

**理由**：

- 50 万条整包对象在 Python 中内存峰值过高，易 OOM。
- 20 万条是保守阈值，常见批次不受影响。
- 临时文件方案实现简单，失败可清理，不引入外部队列。

**执行要求**：

1. 只保留保存接口需要的字段（如 `stdfSeq`）。
2. 达到阈值后写 `${tmp}/stdf-dataset-<session>-<ts>.ndjson`。
3. 保存时流式读取组装请求体；成功/失败都删除临时文件。
4. 失败不保存部分数据。
5. 超 50 万条仍按 SRS 失败并提示缩小范围。

**影响**：IN-05；环境手册 5.1/5.2 已增加变量。

### O-05 真实域名/证书/CIDR

**决策**：按 `network-isolation-plan.md` 已填默认值执行，不再等待外部确认阻塞开发：

| 项 | 值 |
|---|---|
| 应用/数据主机 | `10.11.1.15` |
| 管理员网段 | `10.11.1.0/24` |
| 办公网 | `192.168.0.0/24` |
| VPN/备用 | `192.168.2.0/24` |
| 域名 | `yms-agent.internal` |
| 证书 | `/etc/nginx/certs/yms-agent.crt`、`/etc/nginx/certs/yms-agent.key` |

**理由**：

- 值来自代码配置与历史日志可证信息，已写入网络方案与外部动作模板。
- 开发不依赖真实网络；代码不硬编码，全部走环境变量。
- 生产正式值属于运维签字项，不应阻塞编码。

**执行要求**：

1. 代码、Nginx、脚本中不得硬编码域名/IP，全部用配置或占位符。
2. 上线前运维按现场替换并复核；若实际值不同，只改配置/Nginx，不改代码。
3. 证书 SAN 需覆盖 `yms-agent.internal` 与 `minio.yms-agent.internal`。
4. 安全组保持“443 仅办公网/VPN、18080 禁止直连、数据端口仅应用网段”。

**影响**：部署前；环境手册与 `external-actions/` 已同步。

### O-06 旧前端 SSE 严格程度

**决策**：严格按 SRS 8 类事件；禁止发送心跳/注释行；`error` 后不再发 `done`。

**理由**：

- 前端解析器可能只识别 `event:`/`data:`，注释行会造成兼容风险。
- 8 类事件已足够；`thinking`、`tool_call/tool_done` 可自然保活。
- Nginx `proxy_read_timeout 600s` 覆盖静默期。

**执行要求**：

1. SSE 编码器只输出 `event:`/`data:`/空行。
2. 不发送 `: ping` 或其他注释。
3. 异常发 `error` 后立即结束，不再发 `done`。
4. 逐条 flush；响应头 `X-Accel-Buffering: no`。
5. 事件顺序按 SRS FR-CHAT-001：`status` → `thinking?` → `session` → 工具事件 → `delta*` → `done`。
6. 契约测试断言事件集合与顺序。

**影响**：IN-01；技术方案 3.3 已改为禁止心跳。

---

## 3. 文档同步清单

| 文件 | 变更 |
|---|---|
| `2155/dev/02-technical-design.md` | 版本 v1.1；新增 0.5 评审结论；3.3 禁止心跳；9.8 PPT 模板位置；10.1 MinIO 对外 URL；13.1 pg_trgm 说明；17 改为“风险与决策”，6 项转为已决策 |
| `2155/dev/01-environment-setup.md` | MinIO 访问方式改为独立域名并增加 Nginx 片段；新增 `pg_trgm` 初始化；配置模板增加 `MINIO_PUBLIC_ENDPOINT=https://minio.<DOMAIN>`、`DATASET_SPOOL_THRESHOLD`；验收清单增加 MinIO 域名项 |
| `2155/dev/README.md` | 技术方案状态改为“已完成并评审定稿” |
| `2155/external-actions/nginx-yms-agent.conf` | 增加 `minio.yms-agent.internal` server 块 |
| `2155/external-actions/security-group-rules.csv` | 443 说明补充 MinIO 域名 |
| `2155/dev/decision-record-2026-12-23.md` | 本文件 |

---

## 4. 后续验证项

| 编号 | 验证项 | 时点 | 责任 |
|---|---|---|---|
| V-01 | 证书 SAN 含主站与 MinIO 域名 | 部署前 | 运维 |
| V-02 | 预签名 URL 可下载，Host 与配置一致 | IN-06 | 开发/运维 |
| V-03 | `pg_trgm` 扩展与索引存在 | 环境验收/IN-04 | 开发 |
| V-04 | 20 万条阈值切换到 NDJSON，临时文件清理 | IN-05 | 开发 |
| V-05 | SSE 无心跳、无注释行、`error` 后无 `done` | IN-01 | 开发/测试 |
| V-06 | 代码无硬编码域名/IP/CIDR | 每次评审 | 开发 |
| V-07 | PPT 模板到位或明确缺失 | IN-08 | 产品/开发 |

---

## 5. 遗留与边界

1. 本记录是**开发侧代理决策**，不替代运维/安全对生产网络正式值、证书、安全组的签字。
2. 若上线前运维给出的域名/CIDR 与默认值不同，只改配置与 Nginx；技术方案与代码结构不变。
3. 若产品在 IN-08 前无法提供 PPT 模板，PPT 保持“接口+明确错误”，不阻塞 P0/P1 验收。
4. 若真实前端要求心跳或额外事件，需走契约变更评审，不在本期擅自增加。

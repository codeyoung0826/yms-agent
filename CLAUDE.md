# yms-agent · Claude Code 项目约定

> Python 重构项目。项目根目录：`D:\Work3-py\glorysoft\yms-agent`
> 需求/方案源目录：`D:\Work1-idea\glorysoft\agent\2155`（只读参考；本仓库 `docs/` 为快照）

## 1. 先读什么

新会话按顺序读：

1. `docs/00-handoff.md` — 上一次会话的交接说明
2. `docs/02-technical-design.md` — 技术方案 v1.1（实现依据）
3. `docs/requirements/FINAL-SRS-YMS-Agent-v1.0.md` — 需求与契约基线
4. `docs/01-environment-setup.md` — 环境与配置
5. `docs/03-decision-record-2026-12-23.md` — 评审结论与 D-07 决策

冲突优先级：

```text
FINAL-SRS（行为/字段/阈值/验收）
  > 02-technical-design（技术选型/模块/实现方式）
  > Java 代码（仅用于歧义对照，不作为需求）
```

如源目录文档更新，先同步快照到本仓库 `docs/`，再实现。

## 2. 当前状态

- 需求：81 FR / 104 BR，已冻结。
- 技术方案：v1.1 已评审定稿；O-01~O-06 已决策。
- 环境手册：已完成，待执行验收。
- 代码：**未开始**；第一步为 **IN-01 工程骨架与契约层**（见技术方案第 16 节）。
- 迭代顺序：IN-01 ~ IN-08；每轮代码实现后产出 `docs/iterations/IN-xx-verify.md` 人工验证清单。

## 3. 开发流程

每轮迭代：

1. 对齐本轮 FR 与验收标准。
2. 实现代码与测试。
3. 运行单元/契约测试。
4. 产出 `docs/iterations/IN-xx-verify.md`：前置条件、启动命令、用例表（操作/预期/实际/结论）、证据、失败回传模板。
5. 等人工验证结果；通过后进入下一轮。

不要在未完成前一轮验证清单时直接跳到后续迭代，除非用户明确要求。

## 4. 不可违反的约束

- 对外接口严格按 SRS：16 个端点、8 类 SSE、10 个错误码、12 个下游 API、Dashboard JSON 字段。
- SSE **禁止心跳/注释行**；`error` 后不再发 `done`。
- 应用只监听 `127.0.0.1:18080`；`workers=1`；单实例；进程内状态是设计前提。
- 无应用鉴权、无登录；安全边界是 Nginx + 安全组。
- 写接口不自动重试；`sysDashboardSave/Update`、`stdfFileSearchSave` 必须 `workflowOnly=true`，工具 dispatcher 硬拦截。
- 不迁移旧数据；RAG 索引重建；术语/规则从 JSON 重新导入。
- 模型 DeepSeek `deepseek-chat`；Embedding 本地 `bge-small-zh-v1.5`，512 维，`normalize_embeddings=True`。
- 代码里不得硬编码域名/IP/CIDR/密钥/密码；全部走环境变量。
- 日志不得打印 `Authorization`、Prompt 全文、完整业务数据、密钥。
- 本地文件路径必须 `Path.resolve()` 校验父目录，防穿越。
- 不使用 LangChain/LlamaIndex 作为主链路；手写工具循环（技术方案 6.2）。
- 看板 24 列 / 22 类模板；模板字段不得改。
- 数据集全量分页：1000/页 × 500 页；拉不全失败；20 万条阈值切换临时 NDJSON（`DATASET_SPOOL_THRESHOLD=200000`）。
- PPT 为 P2；模板缺失返回 `PPT_TEMPLATE_STORAGE_MISSING`，不阻塞 IN-01~IN-07。
- 预签名 URL 使用 `MINIO_PUBLIC_ENDPOINT`（生产 `https://minio.<DOMAIN>`）；本地可留空回退本地下载。
- RAG 中文词法使用 `pg_trgm` + 2–4 字 n-gram，不依赖 `zhparser`。
- Python 3.12；本地开发统一使用 Conda 沙箱 `yms_agent`（`C:\Users\Glory\anaconda3\envs\yms_agent`），依赖用 `pip`；**不要在仓库创建 `.venv` 或 `uv venv`**。不提交 `.env`、模型文件、密钥。

## 5. 技术栈与目录

技术栈：FastAPI + Uvicorn、Pydantic v2、httpx、OpenAI SDK、SQLAlchemy async + asyncpg + Alembic、pgvector、boto3、sentence-transformers、APScheduler、tenacity、orjson。

目录以 `docs/02-technical-design.md` 2.1 为准。初始至少包含：

```text
app/{api,core,schemas,chat,routing,tools,rag,dataset,dashboard,export,term,llm,storage,observability}
assets/{prompts,models}
apis/ terms/ templates/dashboard/ migrations/ tests/ scripts/
```

- 同步阻塞库（sentence-transformers、boto3、文档解析）必须放线程池，不阻塞事件循环。
- 对外 JSON 保持 SRS 字段名与大小写，不做 snake_case 自动转换。
- 业务阈值集中在 `app/core/constants.py`，不散落。

## 6. 常用命令（IN-01 建立后生效）

```bash
cd /d/Work3-py/glorysoft/yms-agent
conda activate yms_agent
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 18080 --reload --workers 1
python -m pytest
```

本地依赖（`test-env/`）：

```bash
cd test-env
docker compose up -d
```

下游 mock（复用 `yms_agent` 沙箱，不另建 `.venv`）：

```bash
cd test-env
conda activate yms_agent
python -m pip install -r requirements.txt
python -m uvicorn mock_downstream:app --host 127.0.0.1 --port 8080
```

> Git Bash 若 `conda` 不在 PATH，先执行 `source /c/Users/Glory/anaconda3/etc/profile.d/conda.sh`。
> PyCharm 项目解释器必须指向 `C:\Users\Glory\anaconda3\envs\yms_agent\python.exe`。详见 `docs/00-handoff.md` 2.5。

## 7. 文档维护

- 每轮实现说明/验证清单放 `docs/iterations/IN-xx-*.md`。
- 发现 SRS/技术方案需要修订：先改源目录 `2155/prd` 或 `2155/dev`，再同步本仓库 `docs/` 快照；不要只改快照。
- 不在本仓库重复生成完整 PRD 或技术方案。
- 不把 Java 源码复制进本仓库。

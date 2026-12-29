# yms-agent

YMS STDF 数据分析与良率管理企业 AI Agent 的 Python 重写版。项目按迭代（IN-01 ~ IN-08）交付，契约以 `docs/requirements/FINAL-SRS-YMS-Agent-v1.0.md` 为准，实现依据为 `docs/02-technical-design.md` v1.1。

当前状态：**IN-01 工程骨架与契约层已实现，待人工验证**（见 `docs/iterations/IN-01-verify.md`）。

## 环境

- Python 3.12，统一使用 Conda 沙箱 `yms_agent`（`C:\Users\Glory\anaconda3\envs\yms_agent`）。
- **不要在仓库创建 `.venv` 或 `uv venv`。**
- PyCharm 项目解释器指向上述沙箱的 `python.exe`。

```bash
source /c/Users/Glory/anaconda3/etc/profile.d/conda.sh   # Git Bash
conda activate yms_agent
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt            # 测试依赖
cp .env.example .env                                     # 填入密钥后使用
python scripts/verify_env.py                             # 配置/依赖自检
```

IN-04 起再安装 `requirements-ml.txt`（PyTorch、bge 模型、文档解析）。

## 启动

```bash
# 推荐：读取配置中的 APP_HOST/APP_PORT（强制回环 127.0.0.1）
python -m app

# 本地热重载（生产禁用）
python -m app --reload

# 等价 CLI 方式
python -m uvicorn app.main:app --host 127.0.0.1 --port 18080 --workers 1
```

`workers` 固定为 1：进程内状态（会话任务、看板状态、TTL Store）是设计前提。

## 测试

```bash
python -m pytest
python -m pytest --cov=app --cov-report=term-missing   # 可选覆盖率
```

## 当前可用端点（IN-01）

| 端点 | 状态 |
|---|---|
| `GET /health` | liveness，200 `{"status":"UP"}` |
| `GET /actuator/health` | readiness，组件状态（IN-01 为 UNKNOWN），存在 DOWN 时 503 |
| `POST /api/agent/chat/stream` | SSE 空跑：`status → session → done`，不接入对话编排 |
| 其余 15 个业务端点 | 已注册，返回 501 `NOT_IMPLEMENTED`（标注计划迭代） |

已注册的 16 个业务端点、8 类 SSE 事件、10 个错误码与 SRS 对齐；健康检查端点不占用 16 个业务端点名额。

## 目录

```text
app/{api,core,schemas,observability}   # IN-01 已实现
app/{chat,routing,tools,rag,dataset,dashboard,export,term,llm,storage}  # 按迭代实现
assets/{prompts,models}  apis/  terms/  templates/dashboard/  migrations/  scripts/  tests/
test-env/                                # 本地 PG/Redis/MinIO 编排 + 12 下游 mock
docs/                                    # SRS/技术方案快照与迭代验证清单
```

## 关键约定

- 对外 JSON 字段名与大小写严格按 SRS（camelCase），不做 snake_case 转换。
- SSE 只发送 8 类事件，**禁止心跳/注释行**；`error` 之后不再发 `done`。
- 应用只监听回环地址；无应用鉴权，安全边界为 Nginx + 安全组。
- 业务阈值集中在 `app/core/constants.py`，不进环境变量；密钥只从环境变量读取并用 `SecretStr`。
- 日志携带 `traceId/sessionId/userId/tenantId`，不打印 Authorization、Prompt 全文、完整业务数据。
- 501 `NOT_IMPLEMENTED` 为骨架期脚手架错误码，不属于 SRS 10 个对外错误码，随迭代移除。

## 文档

- `CLAUDE.md`：项目约定与开发流程
- `docs/00-handoff.md`：上下文交接
- `docs/02-technical-design.md`：技术方案
- `docs/requirements/FINAL-SRS-YMS-Agent-v1.0.md`：需求基线
- `docs/iterations/`：每轮人工验证清单

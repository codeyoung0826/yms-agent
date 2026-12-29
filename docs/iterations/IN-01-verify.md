# IN-01 工程骨架与契约层 · 人工验证清单

> 项目：`yms-agent`（Python 重写版）
> 迭代：IN-01（见 `docs/02-technical-design.md` 第 16 节）
> 日期：2026-12-23
> 状态：**代码已完成，自动测试通过，待人工验证**
> 验证范围：工程骨架、配置、日志/Trace、健康检查、统一错误、SSE 编码、16 端点占位

---

## 1. 本轮交付范围

| 类别 | 内容 |
|---|---|
| 应用装配 | `app/main.py`、`app/__main__.py`、`app/core/lifespan.py` |
| 配置 | `app/core/config.py`（pydantic-settings，`SecretStr`，启动不变量校验） |
| 契约常量 | `app/core/constants.py`（10 错误码、8 类 SSE、SRS 3.9 阈值集中） |
| 上下文/日志 | `app/core/context.py`（Trace 中间件）、`app/core/logging.py`（key=value + 上下文 filter） |
| 错误处理 | `app/api/errors.py`、`app/api/middleware.py`（JSON Content-Type） |
| SSE | `app/core/sse.py`、`app/api/routers/chat.py`（`status → session → done` 空跑） |
| 健康检查 | `app/observability/health.py`、`app/api/routers/health.py` |
| 16 端点 | `app/api/routers/{chat,rag,apis,terms,files}.py`（15 个占位返回 501） |
| 目录骨架 | `app/{chat,routing,tools,rag,dataset,dashboard,export,term,llm,storage}`、`assets/`、`apis/`、`terms/`、`templates/dashboard/`、`migrations/`、`scripts/`、`tests/` |
| 工程文件 | `requirements*.txt`、`pyproject.toml`、`.env.example`、`.gitignore`、`README.md`、`scripts/verify_env.py` |
| 测试 | `tests/contract/*`、`tests/unit/*`（共 53 项） |

未包含（按迭代计划）：真实对话编排、LLM 客户端、DB/Redis/MinIO 连接、RAG、数据集、看板、术语库、文件导出。

---

## 2. 前置条件

**执行环境：Git Bash**（PyCharm 底部 Terminal 中新建 Git Bash 会话，或独立的 Git Bash 窗口）。本文所有命令均为 Git Bash 写法。

- [ ] 当前目录：`D:\Work3-py\glorysoft\yms-agent`
- [ ] Conda 沙箱 `yms_agent` 存在且 Python 为 3.12.16
- [ ] 仓库内**没有** `.venv` 目录
- [ ] 已安装依赖：`python -m pip install -r requirements.txt -r requirements-dev.txt`
- [ ] 不需要 PG / Redis / MinIO / DeepSeek Key（IN-01 不连接任何外部依赖）
- [ ] 端口 18080 未被占用

```bash
# 执行环境：Git Bash
source /c/Users/Glory/anaconda3/etc/profile.d/conda.sh
conda activate yms_agent
python --version
python -m pip --version
```

> 说明：`.env` 可不存在，全部使用默认值即可启动；若已复制 `.env.example`，其中的 `<SET_ME>` 占位不会阻塞 IN-01（密钥仅在 IN-02+ 被要求）。

---

## 3. 启动与停止

**执行环境：Git Bash**

```bash
cd /d/Work3-py/glorysoft/yms-agent
source /c/Users/Glory/anaconda3/etc/profile.d/conda.sh   # 若未执行过 conda init bash
conda activate yms_agent

# 启动（推荐，读取 APP_HOST/APP_PORT，强制回环）
python -m app

# 本地热重载
python -m app --reload

# 留证据：输出重定向到日志（先确保目录存在）
mkdir -p _artifacts/var
python -m app > _artifacts/var/server.log 2>&1

# 等价 CLI
python -m uvicorn app.main:app --host 127.0.0.1 --port 18080 --workers 1 --timeout-graceful-shutdown 20
```

停止：`Ctrl+C`（等待在途请求，最长 20 秒）。

> 若在 PowerShell 中误执行本清单命令：行内环境变量要写成 `$env:APP_WORKERS='2'; python -m app`，curl 要写成 `curl.exe` 并把 JSON 中双引号转义为 `\"`。本文以 Git Bash 为准，不再重复列出 PowerShell 版本。

---

## 4. 用例清单

结论栏由验证人填写：`✅ 通过` / `❌ 不通过` / `⚠️ 有疑问`。
“自测实际”为本轮开发侧（Claude）在本机执行的真实结果，可作为对照基线。

**以下 A ~ F 用例的操作命令，执行环境均为 Git Bash**（已在该环境逐条实测）。

**前置条件分两类，请先看清每张表的“前置条件”列：**

- **需要服务运行**（`A-07`、`B-01~B-08`、`C-01~C-11`、`D-01~D-09`、`E-01`、`E-04`）：
  先在**窗口 1** 执行第 3 节的 `python -m app`（或 A-04）并保持运行，再在**窗口 2** 执行这些 curl 命令。服务未启动时 curl 返回 `000`，属前置条件未满足，不是接口缺陷。
- **不需要服务**（`A-01~A-03`、`A-05`、`A-06`、`A-08`、`E-02`、`E-03`、`E-05`、`F-01~F-05`）：
  直接执行即可；其中 `A-05`/`A-06`/`A-08` 会在配置校验阶段立即失败退出（退出码 2），不会启动服务。

### A. 环境与启动

| 编号 | 前置条件 | 操作（Git Bash） | 预期 | 自测实际 | 结论 |
|---|---|---|---|---|---|
| A-01 | 无 | `python --version` | `Python 3.12.x` | `Python 3.12.16` | ✅ |
| A-02 | 无 | `python -m pip --version` | 指向 `anaconda3\envs\yms_agent` | 指向 `yms_agent` | ✅ |
| A-03 | 无 | `python scripts/verify_env.py` | 配置校验通过，依赖全部 `[OK]`，契约目录存在 | 全部 `[OK]`，退出码 0 | ✅ |
| A-04 | 端口 18080 空闲；执行后会占住当前窗口，直到 `Ctrl+C` | `python -m app` | 启动成功并打印 startup 日志（含 version/env/host/port/workers） | 启动成功，日志见 5.1 | ✅ |
| A-05 | 无需服务（立即失败退出，不占端口） | `APP_WORKERS=2 python -m app; echo EXIT=$?` | 启动失败，提示 `APP_WORKERS 必须为 1`，`EXIT=2` | `[FATAL] 配置校验失败：config: Value error, APP_WORKERS 必须为 1…`，`EXIT=2` | ✅ |
| A-06 | 无需服务（立即失败退出，不占端口） | `APP_HOST=0.0.0.0 python -m app; echo EXIT=$?` | 启动失败，提示必须回环地址，`EXIT=2` | `[FATAL] 配置校验失败：config: Value error, APP_HOST 必须是回环地址…`，`EXIT=2` | ✅ |
| A-07 | **服务已启动**（A-04/第 3 节保持运行，另开窗口执行） | `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18080/health` | `200` | `200` | ✅ |
| A-08 | 无需服务（立即失败退出，不占端口） | `APP_WORKERS=2 DEEPSEEK_API_KEY=sk-top-secret python -m app; echo EXIT=$?` | 错误信息含 `APP_WORKERS`，**不含** `sk-top-secret`（配置错误已脱敏），`EXIT=2` | 一致，未出现密钥，`EXIT=2` | ✅ |

> **A 组说明**
> - **A-07 用途**：确认服务启动后健康检查返回 200；必须先完成 A-04 并保持服务运行。
> - **A-05 / A-06 / A-08 用途**：验证“配置校验失败即退出，不进入半可用状态”，均不会启动服务。退出码应为 `2`（`app/__main__.py` 捕获配置错误后的退出码）。
> - **A-08 用途**：同时传入非法 `APP_WORKERS=2` 与假密钥 `DEEPSEEK_API_KEY=sk-top-secret`，确认失败信息只提 `APP_WORKERS`、不把整个配置字典（可能含真实密钥）打印出来，验证配置错误脱敏。
> - 命令末尾 `echo EXIT=$?` 不要省略或漏引号；若提示符变成 `>`，说明引号未闭合，按 `Ctrl+C` 取消后重新执行。

### B. 健康检查与 Trace

| 编号 | 前置条件 | 操作（Git Bash） | 预期 | 自测实际 | 结论 |
|---|---|---|---|---|---|
| B-01 | 服务已启动 | `curl -s http://127.0.0.1:18080/health` | `{"status":"UP"}` | 一致 | ☐ |
| B-02 | 服务已启动 | `curl -s http://127.0.0.1:18080/actuator/health` | 200；`status=UP`；组件 `db/redis/minio/llm/rag` 均 `UNKNOWN`（IN-01 未接依赖） | 一致 | ☐ |
| B-03 | 服务已启动 | `curl -s -i http://127.0.0.1:18080/health`，看响应头 | 响应头有 `X-Trace-Id`，且为合法 UUID | 一致 | ☐ |
| B-04 | 服务已启动 | `curl -s -i -H 'X-Trace-Id: demo-trace-001' http://127.0.0.1:18080/health` | 响应头回显 `x-trace-id: demo-trace-001` | 一致 | ☐ |
| B-05 | 服务已启动 | `curl -s -i -H 'X-B3-TraceId: b3-1' http://127.0.0.1:18080/health`（不传 `X-Trace-Id`） | 回显 `b3-1`（别名优先级：`X-Trace-Id` > `traceId` > `X-B3-TraceId`） | 单元测试覆盖 | ☐ |
| B-06 | 无（代码/单测） | 传恶意头 `X-Trace-Id: "evil\r\nInjected: 1"`<br/>`curl -s -i -H 'X-Trace-Id: "evil\r\nInjected: 1"' http://127.0.0.1:18080/health` | 响应头不含 CR/LF/空格，拒绝头注入 | 单元/契约测试覆盖 | ☐ |
| B-07 | 服务以 `python -m app > _artifacts/var/server.log 2>&1` 方式启动（第 3 节）并已发起过请求 | 检查 `_artifacts/var/server.log` | 访问日志含 `traceId/ sessionId/ userId/ tenantId/ method/ path/ status/ durationMs` | 见 5.2 | ☐ |
| B-08 | 同 B-07（有 `_artifacts/var/server.log` 或终端输出） | 检查日志全文 | 不含 `Authorization`、`Bearer`、密钥、Prompt 全文 | 未出现敏感字段 | ☐ |

### C. 统一错误响应（10 错误码）

| 编号 | 前置条件 | 操作（Git Bash） | 预期（HTTP + code） | 自测实际 | 结论 |
|---|---|---|---|---|---|
| C-01 | 服务已启动 | `curl -s -i http://127.0.0.1:18080/api/agent/nope` | 404 `NOT_FOUND`；结构 `{code,message,path,traceId,timestamp}` | 一致，见 5.3 | ☐ |
| C-02 | 服务已启动 | `curl -s -i http://127.0.0.1:18080/api/agent/chat/stream` | 405 `METHOD_NOT_ALLOWED`，保留 `Allow: POST` | 一致 | ☐ |
| C-03 | 服务已启动 | `curl -s -i -X POST -H 'Content-Type: text/plain' -d '{"message":"hi"}' http://127.0.0.1:18080/api/agent/chat/stream` | 415 `UNSUPPORTED_MEDIA_TYPE` | 一致 | ☐ |
| C-04 | 服务已启动 | `curl -s -i -X POST -H 'Content-Type: application/json' -d '{bad' http://127.0.0.1:18080/api/agent/chat/stream` | 400 `INVALID_REQUEST_BODY` | 一致 | ☐ |
| C-05 | 服务已启动 | `mkdir -p _artifacts/var; printf '{"message": "\xff"}' > _artifacts/var/bad-utf8.json; curl -s -i -X POST -H 'Content-Type: application/json' --data-binary @_artifacts/var/bad-utf8.json http://127.0.0.1:18080/api/agent/chat/stream; rm -f _artifacts/var/bad-utf8.json` | 400 `INVALID_REQUEST_BODY` | 一致 | ☐ |
| C-06 | 服务已启动 | `curl -s -i -X POST -H 'Content-Type: application/json' -d '{"message":""}' http://127.0.0.1:18080/api/agent/chat/stream` | 400 `VALIDATION_ERROR` | 一致 | ☐ |
| C-07 | 服务已启动 | `curl -s -i -X POST -H 'Content-Type: application/json' -d '{"message":"   "}' http://127.0.0.1:18080/api/agent/chat/stream` | 400 `VALIDATION_ERROR`，消息含 `message cannot be blank` | 一致 | ☐ |
| C-08 | 服务已启动 | 4001 字符消息（见 5.4 的 Python 命令） | 400 `VALIDATION_ERROR`（≤4000） | 一致 | ☐ |
| C-09 | 服务已启动 | `sessionId` 65 字符（见 5.4 的 Python 命令） | 400 `VALIDATION_ERROR`（≤64） | 一致 | ☐ |
| C-10 | 服务已启动 | 按 5.4.1 的命令发起一次 404 请求并检查响应中的 `timestamp`（方式一：`python -m json.tool` 格式化后肉眼核对；方式二：Python 正则自动断言格式） | `timestamp` 为带 `+08:00` 的 ISO8601，形如 `2026-12-25T00:01:47+08:00`（秒级，无毫秒） | 一致 | ☐ |
| C-11 | 服务已启动 | 检查错误响应正文 | 无堆栈、SQL、类名、下游敏感信息 | 一致 | ☐ |

### D. SSE 契约（O-06：禁止心跳）

| 编号 | 前置条件 | 操作（Git Bash） | 预期 | 自测实际 | 结论 |
|---|---|---|---|---|---|
| D-01 | 服务已启动 | 见 5.5 的 `curl -s -i -N` 命令 | 200；`Content-Type: text/event-stream; charset=utf-8` | 一致 | ☐ |
| D-02 | 服务已启动 | 同上，看响应头 | `Cache-Control: no-cache`、`X-Accel-Buffering: no` | 一致 | ☐ |
| D-03 | 服务已启动 | 同上，看事件顺序 | 严格 `status → session → done`（IN-01 无 thinking/delta） | 一致 | ☐ |
| D-04 | 服务已启动 | 检查 SSE 正文 | 无 `: ping` 等注释行；只有 `event:`/`data:`/空行 | 一致 | ☐ |
| D-05 | 服务已启动 | 检查 `done` payload | 含 `sessionId, answer, appliedMode=TEXT_ONLY, ragHitCount, ragConfidence, citations`；无 `toolResults` | 一致 | ☐ |
| D-06 | 服务已启动 | 请求带 `sessionId=sid-demo`（见 5.5） | `session` 与 `done` 的 `sessionId` 均为 `sid-demo` | 一致 | ☐ |
| D-07 | 服务已启动 | 不带 `sessionId` 发请求（去掉 `-d` 中的 `sessionId` 字段） | 返回 UUID，且 `session`/`done` 一致 | 契约测试覆盖 | ☐ |
| D-08 | 服务已启动 | 中文消息（UTF-8，见 5.6 的 Python 命令） | 正常返回 SSE；`status.message` 为中文 | 用 Python 脚本验证通过，见 5.6 | ☐ |
| D-09 | 服务已启动 | 4000 字符消息（`python -c 'print("a"*4000)'` 拼接后发送） | 200 SSE，不报错 | 契约测试覆盖 | ☐ |
| D-10 | 无（代码审查） | 代码审查 `app/api/routers/chat.py` | `error` 之后不再发 `done`；无心跳 | 一致 | ☐ |

> 终端编码注意：Git Bash 下直接用 `curl -d` 传中文可能变成非 UTF-8 字节，返回 400 `INVALID_REQUEST_BODY`。这不是缺陷；请用 5.6 的 Python 写法验证中文。

### E. 16 端点占位

| 编号 | 前置条件 | 操作（Git Bash） | 预期 | 自测实际 | 结论 |
|---|---|---|---|---|---|
| E-01 | 服务已启动 | 按 5.7 的 for 循环依次请求 15 个未实现端点（POST 端点带 `-d '{}'`；`chat/detail` 也必须带合法 JSON 请求体，否则先被参数校验拦成 400） | 501；`code=NOT_IMPLEMENTED`；消息标注计划迭代（IN-02/03/04/07） | 15 个端点全部 501，见 5.7 | ☐ |
| E-02 | 无（契约测试） | 对照 SRS 3.1 检查路由表 | 16 个业务端点方法/路径完全一致 | 契约测试通过 | ☐ |
| E-03 | 无（契约测试） | `GET /actuator/health`、`GET /health` | 健康端点存在，且不占用 16 个业务端点名额 | 契约测试通过 | ☐ |
| E-04 | 服务已启动 | `GET /api/agent/terms/rules/stats` 等 rules 子路径 | 不与 `/terms/stats` 冲突 | 请求返回 501 而非误命中 | ☐ |
| E-05 | 无（单元测试） | 检查 501 错误码 | 仅占位端点使用；不影响 SRS 10 个错误码 | 单元测试断言 `SRS_ERROR_CODES` 恰为 10 个 | ☐ |

### F. 自动化质量门

| 编号 | 前置条件 | 操作（Git Bash） | 预期 | 自测实际 | 结论 |
|---|---|---|---|---|---|
| F-01 | 无（测试使用进程内 TestClient，不依赖运行中的服务） | `python -m pytest` | 全部通过 | **53 passed**（0.53s） | ☐ |
| F-02 | 无 | `python -m pytest --cov=app --cov-report=term-missing` | 覆盖率 ≥90% | **94%**（733 statements / 44 missed） | ☐ |
| F-03 | 无 | `python -m ruff check app tests scripts` | 无告警 | `All checks passed!` | ☐ |
| F-04 | 无 | `ls -a | grep -x .venv` | 无输出 | 无 `.venv` | ☐ |
| F-05 | 无 | 检查 `git status`（若已初始化仓库） | 不包含 `.env`、模型、`_artifacts/` | `.gitignore` 已覆盖 | ☐ |

---

## 5. 证据（本轮自测原始输出）

### 5.1 启动日志

```text
2026-12-23T17:19:50.998+08:00 INFO yms_agent.lifespan traceId=- sessionId=- userId=- tenantId=- yms-agent starting version=0.1.0 env=dev host=127.0.0.1 port=18080 workers=1 event=startup
2026-12-23T17:19:50.998+08:00 INFO yms_agent.lifespan traceId=- sessionId=- userId=- tenantId=- 对话编排未接入（IN-01 骨架模式：status/session/done）
2026-12-23T17:19:50.999+08:00 INFO uvicorn.error traceId=- sessionId=- userId=- tenantId=- Application startup complete.
2026-12-23T17:19:50.999+08:00 INFO uvicorn.error traceId=- sessionId=- userId=- tenantId=- Uvicorn running on http://127.0.0.1:18080 (Press CTRL+C to quit)
```

### 5.2 访问日志（含 traceId 与耗时）

```text
2026-12-23T17:19:51.480+08:00 INFO yms_agent.access traceId=log-demo-1 sessionId=- userId=- tenantId=- request completed method=GET path=/health status=200 durationMs=0.6
```

### 5.3 错误响应示例

```http
HTTP/1.1 404 Not Found
x-trace-id: e1750a15-c1a0-4396-bc45-f2306b9de7ba
content-type: application/json

{"code":"NOT_FOUND","message":"Not Found","path":"/api/agent/nope","traceId":"e1750a15-c1a0-4396-bc45-f2306b9de7ba","timestamp":"2026-12-23T17:18:46+08:00"}
```

```http
HTTP/1.1 415 Unsupported Media Type

{"code":"UNSUPPORTED_MEDIA_TYPE","message":"Content-Type must be application/json","path":"/api/agent/chat/stream","traceId":"6dad254d-...","timestamp":"2026-12-23T17:18:46+08:00"}
```

```json
{"code":"VALIDATION_ERROR","message":"message: String should have at most 4000 characters","path":"/api/agent/chat/stream","traceId":"275022da-...","timestamp":"2026-12-23T17:18:49+08:00"}
```

### 5.4 非法 UTF-8 请求体与 Python 通用请求写法

**执行环境：Git Bash**

C-05（非法 UTF-8 请求体）：

```bash
mkdir -p _artifacts/var
printf '{"message": "\xff"}' > _artifacts/var/bad-utf8.json
curl -s -i -X POST -H 'Content-Type: application/json' \
  --data-binary @_artifacts/var/bad-utf8.json http://127.0.0.1:18080/api/agent/chat/stream
rm -f _artifacts/var/bad-utf8.json
```

C-08（4001 字符消息）与 C-09（`sessionId` 65 字符）：

```bash
# C-08
python - <<'PY'
import json, urllib.request, urllib.error
req = urllib.request.Request(
    "http://127.0.0.1:18080/api/agent/chat/stream",
    data=json.dumps({"message": "a" * 4001}).encode("utf-8"),
    headers={"Content-Type": "application/json"},
)
try:
    urllib.request.urlopen(req)
except urllib.error.HTTPError as e:
    print(e.code, e.read().decode())
PY

# C-09
python - <<'PY'
import json, urllib.request, urllib.error
req = urllib.request.Request(
    "http://127.0.0.1:18080/api/agent/chat/stream",
    data=json.dumps({"message": "hi", "sessionId": "s" * 65}).encode("utf-8"),
    headers={"Content-Type": "application/json"},
)
try:
    urllib.request.urlopen(req)
except urllib.error.HTTPError as e:
    print(e.code, e.read().decode())
PY
```

预期/实测：

```json
{"code":"INVALID_REQUEST_BODY","message":"Request body is not valid JSON","path":"/api/agent/chat/stream","traceId":"74c24612-...","timestamp":"2026-12-23T17:19:55+08:00"}
```

### 5.4.1 C-10：检查错误响应 timestamp（可选执行）

**执行环境：Git Bash**，前置条件：服务已启动（A-04 / 第 3 节）。

**方式一：肉眼核对**（格式化输出，直接看 `timestamp` 字段）

```bash
curl -s http://127.0.0.1:18080/api/agent/nope | python -m json.tool
```

实测输出：

```json
{
    "code": "NOT_FOUND",
    "message": "Not Found",
    "path": "/api/agent/nope",
    "traceId": "1f8f8fac-4181-4288-9c67-a191b74b539b",
    "timestamp": "2026-12-25T00:01:47+08:00"
}
```

核对要点：`timestamp` 形如 `YYYY-MM-DDTHH:MM:SS+08:00`（秒级、带 `+08:00` 偏移、无毫秒）。

**方式二：自动断言**（命令会打印 timestamp；格式不符则报错并返回非 0 退出码）

```bash
curl -s http://127.0.0.1:18080/api/agent/nope | python -c "
import json, re, sys
data = json.load(sys.stdin)
ts = data['timestamp']
print('timestamp =', ts)
assert re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+08:00', ts), 'timestamp 格式不符合预期'
print('OK: ISO8601 且带 +08:00')
"
echo "exit=$?"
```

实测输出：

```text
timestamp = 2026-12-25T00:01:47+08:00
OK: ISO8601 且带 +08:00
exit=0
```

> 说明：`timestamp` 取配置时区 `TZ`（默认 `Asia/Shanghai`），OS 时区不影响结果；`+08:00` 为固定要求。

### 5.5 SSE 原始响应

**执行环境：Git Bash**

```bash
curl -s -i -N -X POST -H 'Content-Type: application/json' \
  -d '{"message":"hello","sessionId":"sid-demo"}' \
  http://127.0.0.1:18080/api/agent/chat/stream
```

```http
HTTP/1.1 200 OK
content-type: text/event-stream; charset=utf-8
cache-control: no-cache
connection: keep-alive
x-accel-buffering: no
x-trace-id: 9ae0eba7-c954-4103-b213-8ef94206db92
transfer-encoding: chunked

event: status
data: {"stage":"prepare","message":"正在准备对话…"}

event: session
data: {"sessionId":"sid-demo"}

event: done
data: {"sessionId":"sid-demo","answer":"","appliedMode":"TEXT_ONLY","ragHitCount":0,"ragConfidence":0.0,"citations":[]}
```

检查点：无 `:` 开头的行；事件顺序固定；`done` 后流结束。

### 5.6 中文消息（UTF-8）

**执行环境：Git Bash**

```bash
python - <<'PY'
import json, urllib.request
body = json.dumps({"message": "你好", "sessionId": "sid-demo"}).encode("utf-8")
req = urllib.request.Request(
    "http://127.0.0.1:18080/api/agent/chat/stream",
    data=body,
    headers={"Content-Type": "application/json"},
)
with urllib.request.urlopen(req) as response:
    print(response.status)
    print(response.read().decode("utf-8"))
PY
```

实测：`200`，三事件完整，中文 `正在准备对话…` 未被转义。

### 5.7 占位端点

```http
HTTP/1.1 501 Not Implemented
content-type: application/json
x-trace-id: b690e4c5-...

{"code":"NOT_IMPLEMENTED","message":"端点尚未实现，计划在 IN-04 接入","path":"/api/agent/rag/reindex","traceId":"b690e4c5-...","timestamp":"2026-12-23T17:18:49+08:00"}
```

**执行环境：Git Bash** 一键遍历 15 个未实现端点（POST 端点需带 JSON 请求体；`chat/detail` 复用 `ChatRequest`，必须带合法 `message`，`{}` 会先被参数校验拦成 400）：

```bash
echo "/api/agent/chat/detail -> $(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -d '{"message":"ping"}' http://127.0.0.1:18080/api/agent/chat/detail)"
for path in /api/agent/rag/stats /api/agent/rag/retrieve /api/agent/apis/stats /api/agent/terms/stats /api/agent/terms/rules/stats /api/agent/terms/enrich /api/agent/files/local; do
  echo "$path -> $(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:18080$path)"
done
for path in /api/agent/rag/reindex /api/agent/apis/reload /api/agent/terms/reload /api/agent/terms/rules/reload /api/agent/terms/upsert /api/agent/terms/learn /api/agent/terms/batch-upsert; do
  echo "$path -> $(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:18080$path)"
done
```

> 注意：Git Bash（MSYS）会把 `-w` 格式串中以 `/` 开头的部分误转成 Windows 路径，因此不要写 `-w '/api/... -> %{http_code}\n'`，改用 `echo "路径 -> $(curl ...)"`。

实测输出（15 行全部 501）：

```text
/api/agent/chat/detail -> 501
/api/agent/rag/stats -> 501
/api/agent/rag/retrieve -> 501
/api/agent/apis/stats -> 501
/api/agent/terms/stats -> 501
/api/agent/terms/rules/stats -> 501
/api/agent/terms/enrich -> 501
/api/agent/files/local -> 501
/api/agent/rag/reindex -> 501
/api/agent/apis/reload -> 501
/api/agent/terms/reload -> 501
/api/agent/terms/rules/reload -> 501
/api/agent/terms/upsert -> 501
/api/agent/terms/learn -> 501
/api/agent/terms/batch-upsert -> 501
```

### 5.8 自动化结果

```text
python -m pytest -q              → 53 passed
python -m pytest --cov=app ...   → TOTAL 733 statements, 44 missed, 94%
python -m ruff check app tests scripts → All checks passed!
```

### 5.9 配置自检

```text
[OK] 配置校验通过
{ "appEnv": "dev", "host": "127.0.0.1", "port": 18080, "workers": 1,
  "logLevel": "INFO", "tz": "Asia/Shanghai", ... }
[OK] fastapi==0.168.4
[OK] uvicorn==0.58.0
...
```

---

## 6. 本轮实现说明与已知偏差（需验证人知悉）

1. **依赖拆分为三个文件**：`requirements.txt`（IN-01~IN-03 运行时）、`requirements-dev.txt`（测试/ruff）、`requirements-ml.txt`（IN-04 起的 torch/sentence-transformers/文档解析）。技术方案 2.3 为“建议清单”，拆分为避免 IN-01 安装数 GB 的无用依赖；`requirements.txt` 为安装入口。
2. **未使用 `pyproject.toml` 管理依赖**：`pyproject.toml` 仅承载 pytest/ruff 配置（交接文档 2.5.4 允许 `requirements.txt`），避免双份依赖漂移。
3. **健康组件为 `UNKNOWN`**：IN-01 尚未接入 DB/Redis/MinIO/LLM/RAG 客户端，组件不伪造 `UP`；整体 `UP`。存在 `DOWN` 时 `/actuator/health` 返回 503，该分支待 IN-02+ 注册检查器后验证。
4. **占位端点使用 501 `NOT_IMPLEMENTED`**：不属于 SRS 10 个对外错误码，仅骨架期脚手架；每个占位按计划迭代标注（IN-02/03/04/07），落地时移除。`tests/unit/test_constants.py` 锁定 SRS 恰为 10 码。
5. **契约资产未加载**：`assets/prompts`、`apis/`、`terms/`、`templates/dashboard/` 目前为空目录，启动仅 WARN。技术方案 2.4 要求“资产缺失启动失败”，将在对应迭代（IN-03/04/06）资产入库后启用强校验。
6. **liveness/readiness 映射**：`/health` 作为 liveness，`/actuator/health` 作为 readiness，不额外增加 `/actuator/health/liveness|readiness` 子路径，保持对外端点面最小。
7. **优雅停机**：`python -m app` 已设置 `timeout_graceful_shutdown=20`；若用等价 CLI 启动，请附带 `--timeout-graceful-shutdown 20`。
8. **FastAPI 0.168 变化**：`include_router` 改为惰性包含，`app.routes` 不再展开子路由；契约测试改用 OpenAPI schema 校验路由表，并已移除被弃用的 `ORJSONResponse`。
9. **错误响应编码**：统一使用 `orjson` + `Response` 输出，`timestamp` 固定带 `+08:00`；非 UTF-8 请求体归入 `INVALID_REQUEST_BODY`。
10. **中文 curl 编码**：Git Bash 下 `curl -d` 传中文可能变成非 UTF-8 字节（返回 400 `INVALID_REQUEST_BODY`），属终端编码问题，用 5.6 的 Python 方式验证。
11. **配置错误脱敏**：Pydantic 默认错误信息会附带整个输入字典（可能含密钥），`get_settings()` 捕获后只保留字段名与原因，抛 `ConfigurationError`；启动与 `verify_env.py` 均输出脱敏信息。
12. **执行环境**：本清单全部命令均以 **Git Bash** 为准（第 1~9 节已按 Git Bash 重写并统一标注）。若改用 PowerShell，行内环境变量需写 `$env:APP_WORKERS='2'; python -m app`，curl 需写 `curl.exe` 且 JSON 双引号转义为 `\"`；`powershell` 不在本文验证范围内。

---

## 7. 失败回传模板

验证不通过时，请回传以下信息（缺项会导致无法定位）：

```text
用例编号：C-04
操作命令（Git Bash）：curl -s -i -X POST -H 'Content-Type: application/json' -d '{bad' http://127.0.0.1:18080/api/agent/chat/stream
实际输出：
<粘贴完整 HTTP 响应或 SSE 片段>

预期：400 INVALID_REQUEST_BODY
日志 traceId：<响应头 X-Trace-Id 或错误体 traceId>
服务端日志：
<粘贴 _artifacts/var/server.log 中同一 traceId 的相邻行>

环境：Windows 11 / Python 3.12.16 / APP_ENV=dev / 启动方式：python -m app
备注：<是否可稳定复现、是否仅特定消息触发>
```

---

## 8. 验证结论

| 项 | 结果 |
|---|---|
| A 环境与启动（8 项） | ✅ 通过 ☐ 不通过 |
| B 健康与 Trace（8 项） | ✅ 通过 ☐ 不通过 |
| C 统一错误（11 项） | ✅ 通过 ☐ 不通过 |
| D SSE 契约（10 项） | ✅ 通过 ☐ 不通过 |
| E 16 端点占位（5 项） | ✅ 通过 ☐ 不通过 |
| F 自动化质量门（5 项） | ✅ 通过 ☐ 不通过 |

- 验证人：__________
- 验证日期：__________
- 结论：✅ 通过，可进入 IN-02　☐ 有条件通过（问题记录在第 7 节）　☐ 不通过
- 遗留问题：

| 编号 | 问题 | 影响 | 处理计划 |
|---|---|---|---|
| | | | |

---

## 9. 通过后下一步（IN-02 预告）

- DeepSeek 客户端与流式工具循环骨架；`/chat/stream` 接入真实编排。
- `/chat/detail` 同步实现。
- Redis 会话记忆与每轮清理；模型超时/401 的可读错误。
- 启动时启用 `require_runtime_credentials()`（DEEPSEEK / Redis）。

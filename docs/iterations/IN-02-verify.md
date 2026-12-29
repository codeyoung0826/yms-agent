# IN-02 对话主链路 · 人工验证清单

> 项目：`yms-agent`（Python 重写版）
> 迭代：IN-02（见 `docs/02-technical-design.md` 第 16 节）
> 日期：2026-12-28
> 状态：**代码已完成，自动测试通过，待人工验证**
> 验证范围：DeepSeek 客户端、工具循环骨架、Redis 记忆、`/chat/stream` 流式回答、`/chat/detail` 同步详情、契约资产加载、启动依赖校验

---

## 1. 本轮交付范围

| 类别 | 内容 |
|---|---|
| 契约资产 | `assets/prompts/*.txt`（9 个 Prompt，取自 Java 源仓库）；`apis/default-apis.json`（12 个 API，按 SRS 3.6 为 `sysDashboardSave`/`sysDashboardUpdate` 补 `workflowOnly=true`、`workflowName=generateDashboardJsonFile`） |
| Prompt/目录加载 | `app/llm/prompts.py`、`app/routing/api_catalog.py`、`app/schemas/api.py`（缺失即启动失败） |
| DeepSeek 客户端 | `app/llm/client.py`（OpenAI SDK；流式 + 工具调用；超时/401/403/429/5xx 可读错误；日志不打印 Prompt/回答/密钥） |
| 工具循环 | `app/llm/tool_loop.py`、`app/tools/registry.py`（流式边收边发；前 200 字符缓冲；`tool_call → tool_done`；最多 8 轮；IN-02 仅 `listAvailableApis`） |
| 对话编排 | `app/chat/orchestration.py`、`app/chat/detail.py`、`app/chat/memory.py`、`app/chat/services.py` |
| 路由 | `app/api/routers/chat.py`：`/chat/stream`、`/chat/detail` 接入真实编排；其余 14 个端点仍为 501 占位 |
| Redis 记忆 | `app/storage/redis.py`（Key `agent:chat:memory:<sessionId>`；每轮开始/结束清空；Redis 不可用降级不阻塞） |
| 启动与健康 | `app/core/lifespan.py`、`app/__main__.py`（启动校验 DeepSeek+Redis、Prompt/API 资产；`/actuator/health` 的 `redis` 组件为真实 PING） |
| 测试 | 新增 `tests/contract/test_chat.py`、`tests/unit/test_in02_assets.py`、`tests/unit/test_llm_client.py`、`tests/fakes.py`；共 **112** 项 |

**IN-02 不包含**（按迭代计划）：术语/RAG/API 路由与重排/门控、`callHttpApi` 等其余工具、短路链、看板、数据集、导出、PPT、MinIO/PostgreSQL 接入。

---

## 2. 前置条件

**执行环境：Git Bash**（PyCharm 底部 Terminal 中新建 Git Bash 会话，或独立的 Git Bash 窗口）。本文所有命令均为 Git Bash 写法。

- [ ] 当前目录：`D:\Work3-py\glorysoft\yms-agent`
- [ ] Conda 沙箱 `yms_agent` 存在且 Python 为 3.12.16
- [ ] 仓库内**没有** `.venv` 目录
- [ ] 仓库根 `.env` 已存在且包含有效的 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`REDIS_URL`（本机 `.env` 已就绪；`.env` 不提交 git，不要在终端回显其内容）
- [ ] Redis 可达（本机 `.env` 指向 `10.11.1.15:6379/1`；该 Redis 为 5.0.14，不支持 RESP3，代码已固定 `protocol=2`）
- [ ] 端口 18080 未被占用

```bash
# 执行环境：Git Bash
source /c/Users/Glory/anaconda3/etc/profile.d/conda.sh
conda activate yms_agent
python --version
python scripts/verify_env.py
```

预期：`verify_env.py` 输出 `[OK] Prompt 资产：9 个`、`[OK] API 目录：12 个（可见 12 个）`、`[OK] 运行凭据：DEEPSEEK_API_KEY/DEEPSEEK_BASE_URL、REDIS_URL 已配置`。

> 没有 `.env` 或缺少 `DEEPSEEK_API_KEY`/`REDIS_URL` 时，`python -m app` 会立即以 `[FATAL] 缺少运行所需配置：…` 退出（退出码 2），不会进入半可用状态。

---

## 3. 启动与停止

**执行环境：Git Bash**

```bash
cd /d/Work3-py/glorysoft/yms-agent
source /c/Users/Glory/anaconda3/etc/profile.d/conda.sh   # 若未执行过 conda init bash
conda activate yms_agent

# 启动（读取 .env 与 APP_HOST/APP_PORT，强制回环）
python -m app

# 本地热重载（开发用）
python -m app --reload

# 留证据：输出重定向到日志（先确保目录存在）
mkdir -p _artifacts/var
python -m app > _artifacts/var/server.log 2>&1

# 等价 CLI
python -m uvicorn app.main:app --host 127.0.0.1 --port 18080 --workers 1 --timeout-graceful-shutdown 20
```

预期启动日志包含：`runtime services ready prompts=9 apis=12 tools=1`、`对话编排已接入（IN-02：DeepSeek 流式 + listAvailableApis 工具循环）`。

停止：`Ctrl+C`（等待在途请求，最长 20 秒）。

> 若在 PowerShell 中误执行本清单命令：行内环境变量要写成 `$env:DEEPSEEK_API_KEY='sk-xxx'; python -m app`，curl 要写成 `curl.exe` 并把 JSON 中双引号转义为 `\"`。本文以 Git Bash 为准，不再重复列出 PowerShell 版本。

---

## 4. 用例清单

结论栏由验证人填写：`✅ 通过` / `❌ 不通过` / `⚠️ 有疑问`。
“自测实际”为本轮开发侧（Claude）在本机执行的真实结果，可作为对照基线。

**以下 A ~ F 用例的操作命令，执行环境均为 Git Bash**（已在该环境逐条实测）。

**前置条件分两类，请先看清每张表的“前置条件”列：**

- **需要服务运行**（`A-06~A-10`、`B-01~B-09`、`C-01~C-09`、`D-01~D-07`、`E-01`）：
  先在**窗口 1** 执行第 3 节的 `python -m app`（或 A-04）并保持运行，再在**窗口 2** 执行这些命令。服务未启动时 curl 返回 `000`，属前置条件未满足，不是接口缺陷。
- **不需要服务**（`A-01~A-03`、`A-05`、`A-11~A-16`、`E-02~E-05`、`F-01~F-05`）：
  直接执行即可；其中 `A-05`、`A-11~A-16` 会在配置/资产校验阶段立即失败退出（退出码 2），不会启动服务。

### A. 环境、配置与启动

| 编号 | 前置条件 | 操作（Git Bash） | 预期 | 自测实际 | 结论 |
|---|---|---|---|---|---|
| A-01 | 无 | `python --version` | `Python 3.12.x` | `Python 3.12.16` | ✅ |
| A-02 | 无 | `python -m pip --version` | 指向 `anaconda3\envs\yms_agent` | 指向 `yms_agent` | ✅ |
| A-03 | 无 | `python scripts/verify_env.py` | 依赖全部 `[OK]`；`Prompt 资产：9 个`；`API 目录：12 个（可见 12 个）`；运行凭据 `[OK]` | 全部 `[OK]`，退出码 0 | ✅ |
| A-04 | 端口 18080 空闲；执行后会占住当前窗口，直到 `Ctrl+C` | `python -m app` | 启动成功并打印 startup 日志；含 `runtime services ready prompts=9 apis=12 tools=1`、`对话编排已接入（IN-02…）` | 启动成功，`/health` 200 | ✅ |
| A-05 | 无需服务（立即失败退出，不占端口） | `APP_WORKERS=2 python -m app; echo EXIT=$?` | 启动失败，提示 `APP_WORKERS 必须为 1`，`EXIT=2` | `[FATAL] 配置校验失败：…APP_WORKERS 必须为 1…`，`EXIT=2` | ✅ |
| A-06 | 服务已启动 | `curl -s http://127.0.0.1:18080/health` | `{"status":"UP"}` | 一致 | ✅ |
| A-07 | 服务已启动 | `curl -s http://127.0.0.1:18080/actuator/health` | 200；`status=UP`；`components.redis.status=UP`；`db`/`minio`/`llm`/`rag` 为 `UNKNOWN` | 一致 | ✅ |
| A-08 | 无需服务（立即失败退出） | `DEEPSEEK_API_KEY= REDIS_URL= python -m app; echo EXIT=$?` | 启动失败，提示缺少 `DEEPSEEK_API_KEY/DEEPSEEK_BASE_URL`、`REDIS_URL`，`EXIT=2`；不得输出任何密钥值 | 一致，`EXIT=2` | ✅ |
| A-09 | 无需服务（立即失败退出） | 见 5.1 的缺失资产命令（临时把 `APP_PROMPT_DIR` 指向空目录） | 启动失败，`[FATAL] Prompt 契约资产缺失…`，`EXIT=2` | 一致，`EXIT=2` | ☐ |
| A-10 | 无需服务（立即失败退出） | 见 5.1 的缺失 API 目录命令 | 启动失败，`[FATAL] API 目录为空（未找到 *.json）…`，`EXIT=2` | 一致，`EXIT=2` | ☐ |
| A-11 | 无（文件检查） | `ls assets/prompts/*.txt \| wc -l`；`ls apis/*.json` | 9 个 Prompt 文件；`apis/default-apis.json` | 9；`default-apis.json` | ✅ |
| A-12 | 无（文件检查） | 见 5.2 的 API 目录标记检查命令 | `sysDashboardSave`、`sysDashboardUpdate`、`stdfFileSearchSave` 均为 `workflowOnly=true`；`sysDashboardSave/Update` 的 `workflowName=generateDashboardJsonFile`；总数 12 | 一致 | ✅ |
| A-13 | 无 | `git status --short | grep -E "^\?\? \.env\|\.env$"` | 无输出（`.env` 未被跟踪） | 无输出 | ✅ |
| A-14 | 服务已启动 | `curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:18080/api/agent/apis/stats` | `501`（IN-03 占位仍存在） | 一致 | ✅ |
| A-15 | 无需服务 | 检查 `.env.example` 是否仍有 `DEEPSEEK_API_KEY=<SET_ME>` 占位 | `.env.example` 不含真实密钥；仓库内无 `sk-` 开头的真实 Key | 一致 | ✅ |
| A-16 | 无需服务 | 检查仓库未创建 `.venv` | `ls -d .venv` 报不存在 | 不存在 | ✅ |

> **A 组说明**
> - `A-05`/`A-08`/`A-09`/`A-10` 验证“配置或契约资产校验失败即退出，不进入半可用状态”，均不会启动服务；退出码应为 `2`（`app/__main__.py` 捕获后的退出码）。
> - 命令末尾 `echo EXIT=$?` 不要省略或漏引号；若提示符变成 `>`，说明引号未闭合，按 `Ctrl+C` 取消后重新执行。
> - **A-09/A-10 会临时创建 `_artifacts/tmp-empty-prompts` / `_artifacts/tmp-empty-apis`，执行完请删除**（命令中已带 `rmdir`）。

### B. 健康检查、Trace 与日志

| 编号 | 前置条件 | 操作（Git Bash） | 预期 | 自测实际 | 结论 |
|---|---|---|---|---|---|
| B-01 | 服务已启动 | `curl -s http://127.0.0.1:18080/health` | `{"status":"UP"}` | 一致 | ✅ |
| B-02 | 服务已启动 | `curl -s http://127.0.0.1:18080/actuator/health` | `redis` 为 `UP`；其余 `UNKNOWN`；`status=UP` | 一致 | ✅ |
| B-03 | 服务已启动 | `curl -s -D - -o /dev/null http://127.0.0.1:18080/health \| grep -i x-trace-id` | 有 `X-Trace-Id` 响应头 | 一致 | ✅ |
| B-04 | 服务已启动 | `curl -s -D - -o /dev/null -H 'X-Trace-Id: trace-in02-001' http://127.0.0.1:18080/health \| grep -i x-trace-id` | 回显 `trace-in02-001` | 一致 | ✅ |
| B-05 | 服务已启动 | 发起一次对话（见 5.3），再在 `_artifacts/var/server.log` 中按响应头 traceId 搜索 | 同 traceId 的日志覆盖 `request completed` 与 `llm call completed` | 一致 | ☐ |
| B-06 | 服务已启动 | 检查 `_artifacts/var/server.log` 中 LLM 日志 | 含 `elapsedMs=`、`promptTokens=`/`totalTokens=`；不含 Prompt 全文、回答全文、`Authorization`、`sk-` 开头的 Key | 一致 | ☐ |
| B-07 | 服务（模拟 Redis 不可用）见 5.4 | 启动时 `REDIS_URL=redis://127.0.0.1:6399/0 python -m app`，再请求 `/actuator/health` | 启动不被阻塞；日志有 `Redis 不可用，对话记忆降级为空`；`/actuator/health` 返回 503 且 `redis=DOWN` | 一致 | ☐ |
| B-08 | 同上 | 在 B-07 的服务上执行 5.3 的流式对话 | 仍返回 `status/session/delta…/done`，对话不被 Redis 故障阻塞 | 一致（见 5.4） | ☐ |
| B-09 | 服务已启动 | 检查 `_artifacts/var/server.log` 中工具调用日志 | `tool executed name=listAvailableApis elapsedMs=… failed=False`；无完整业务数据/密钥 | 一致 | ✅ |

### C. 统一错误与输入校验

| 编号 | 前置条件 | 操作（Git Bash） | 预期 | 自测实际 | 结论 |
|---|---|---|---|---|---|
| C-01 | 服务已启动 | `curl -s -i -X POST -H 'Content-Type: application/json' -d '{"message":""}' http://127.0.0.1:18080/api/agent/chat/stream` | 400 `VALIDATION_ERROR` | 一致 | ☐ |
| C-02 | 服务已启动 | `curl -s -i -X POST -H 'Content-Type: application/json' -d '{"message":"   "}' http://127.0.0.1:18080/api/agent/chat/stream` | 400 `VALIDATION_ERROR`，消息含 `message cannot be blank` | 一致 | ☐ |
| C-03 | 服务已启动 | `curl -s -i -X POST -H 'Content-Type: application/json' -d '{"message":"hi","sessionId":"'"$(python -c 'print("s"*65)')"'"}' http://127.0.0.1:18080/api/agent/chat/stream` | 400 `VALIDATION_ERROR`（≤64） | 一致 | ☐ |
| C-04 | 服务已启动 | `curl -s -i -X POST -H 'Content-Type: application/json' -d '{bad' http://127.0.0.1:18080/api/agent/chat/stream` | 400 `INVALID_REQUEST_BODY` | 一致 | ☐ |
| C-05 | 服务已启动 | `curl -s -i -X POST -H 'Content-Type: text/plain' -d '{"message":"hi"}' http://127.0.0.1:18080/api/agent/chat/stream` | 415 `UNSUPPORTED_MEDIA_TYPE` | 一致 | ☐ |
| C-06 | 服务已启动 | `curl -s -i -X POST -H 'Content-Type: application/json' -d '{"message":"hi"}' http://127.0.0.1:18080/api/agent/chat/detail`（正常请求，见 5.5） | 200；`ChatDetailResult` 六个字段齐全 | 一致 | ☐ |
| C-07 | 服务（错误 Key）见 5.6 | `DEEPSEEK_API_KEY=sk-invalid-key-for-test python -m app`，再请求 `/chat/stream` | HTTP 200；事件以 `error` 收尾且无 `done`；`error.message` 含 `模型鉴权失败`；不得回显 Key | 一致 | ☐ |
| C-08 | 服务（错误 Key）见 5.6 | 同上，请求 `/chat/detail` | 502 `DOWNSTREAM_ERROR`；`message` 含 `模型鉴权失败`；`path`/`traceId`/`timestamp` 齐全 | 一致 | ☐ |
| C-09 | 服务（超时）见 5.7 | `DEEPSEEK_TIMEOUT_SECONDS=0.001 DEEPSEEK_MAX_RETRIES=0 python -m app`，请求 `/chat/stream` 与 `/chat/detail` | 流式以 `error` 收尾（`模型响应超时`，无 `done`）；详情 502 `DOWNSTREAM_ERROR`（含 `超时`） | 一致 | ☐ |

### D. SSE 契约（O-06：禁止心跳）

| 编号 | 前置条件 | 操作（Git Bash） | 预期 | 自测实际 | 结论 |
|---|---|---|---|---|---|
| D-01 | 服务已启动 | 见 5.3 的 `curl -sS -i -N` 命令 | 200；`Content-Type: text/event-stream; charset=utf-8` | 一致 | ☐ |
| D-02 | 服务已启动 | 同上，看响应头 | `Cache-Control: no-cache`、`X-Accel-Buffering: no`、`X-Trace-Id` | 一致 | ☐ |
| D-03 | 服务已启动 | 同上，看事件顺序 | `status → session → delta… → done`（无工具调用时）；至少包含 `status`、`session`、`done` | 一致 | ☐ |
| D-04 | 服务已启动 | 检查 SSE 正文 | 无 `: ping` 等注释行；只有 `event:`/`data:`/空行 | 一致 | ☐ |
| D-05 | 服务已启动 | 检查 `done` payload | 含 `sessionId, answer, appliedMode=TEXT_ONLY, ragHitCount=0, ragConfidence=0.0, citations=[]`；无工具调用时**不含** `toolResults` | 一致 | ☐ |
| D-06 | 服务已启动 | 请求带 `sessionId=sid-in02-demo`（见 5.3） | `session` 与 `done` 的 `sessionId` 均为 `sid-in02-demo` | 一致 | ☐ |
| D-07 | 服务已启动 | 不带 `sessionId` 发请求 | 返回 UUID，且 `session`/`done` 一致 | 一致 | ☐ |
| D-08 | 服务已启动 | 工具调用场景（见 5.8：消息含“有哪些接口”) | 事件顺序为 `status → session → tool_call → tool_done → delta… → done`；`tool_call` 在 `tool_done` 前 | 一致 | ☐ |
| D-09 | 服务已启动 | 检查 5.8 的 `tool_call` / `tool_done` payload | `tool_call` 为 `{name, arguments}`；`tool_done` 为 `{name, failed, result}`，`result` 长度 ≤ 500 字符 | 一致（`result` 恰 500 字符） | ☐ |
| D-10 | 服务已启动 | 检查 5.8 的 `done` payload | `answer` 为依据目录生成的文本回答；`listAvailableApis` 为内部工具，**不出现在** `done.toolResults` 中 | 一致 | ☐ |
| D-11 | 服务已启动 | 一次对话完成后检查 Redis（见 5.9） | `agent:chat:memory:sid-in02-demo` 不存在（每轮开始/结束清空） | 一致 | ☐ |
| D-12 | 服务已启动 | 同一 `sessionId` 连续两轮（见 5.9） | 第一轮名称/事实不被第二轮回答继承（第二轮回答不知道第一轮内容）；不串状态 | 一致（见 5.9） | ☐ |

### E. 端点与占位

| 编号 | 前置条件 | 操作（Git Bash） | 预期 | 自测实际 | 结论 |
|---|---|---|---|---|---|
| E-01 | 服务已启动 | 按 5.10 的 for 循环依次请求 14 个未实现端点（POST 端点带 `-d '{}'`） | 14 个全部 501；`code=NOT_IMPLEMENTED`；消息标注计划迭代（IN-03/04/07） | 14 个全部 501 | ☐ |
| E-02 | 无（契约测试） | 对照 SRS 3.1 检查路由表 | 16 个业务端点方法/路径完全一致 | 契约测试通过 | ☐ |
| E-03 | 无（契约测试） | `POST /api/agent/chat/stream`、`POST /api/agent/chat/detail` | 已实现，不再返回 501 | 契约测试通过 | ☐ |
| E-04 | 服务已启动 | `GET /api/agent/terms/rules/stats` 等 rules 子路径 | 不与 `/terms/stats` 冲突，返回 501 | 一致 | ☐ |
| E-05 | 无（单元测试） | 检查 501 错误码 | 仅占位端点使用；不影响 SRS 10 个错误码 | 单元测试断言 `SRS_ERROR_CODES` 恰为 10 个 | ☐ |

### F. 自动化质量门

| 编号 | 前置条件 | 操作（Git Bash） | 预期 | 自测实际 | 结论 |
|---|---|---|---|---|---|
| F-01 | 无（测试使用进程内 TestClient + FakeLlm/FakeRedis，不依赖运行中的服务） | `python -m pytest` | 全部通过 | **112 passed** | ☐ |
| F-02 | 无 | `python -m pytest --cov=app --cov-report=term-missing` | 覆盖率不显著下降（本轮 93%） | TOTAL 93% | ☐ |
| F-03 | 无 | `python -m ruff check app tests scripts` | `All checks passed!` | 一致 | ☐ |
| F-04 | 无（代码审查） | 代码审查 `app/llm/client.py`、`app/chat/orchestration.py` | 不打印 Prompt 全文/回答全文/Authorization/密钥；日志只含用途/耗时/token | 一致 | ☐ |
| F-05 | 无 | `git status --short` | 不含 `.env`、`_artifacts/`、模型或密钥文件 | 一致 | ☐ |

---

## 5. 关键用例操作与实测证据

以下命令的执行环境均为 **Git Bash**，且需先 `conda activate yms_agent`。

### 5.1 缺失资产启动失败（A-09 / A-10）

```bash
# A-09：Prompt 缺失
mkdir -p _artifacts/tmp-empty-prompts



# A-10：API 目录为空
mkdir -p _artifacts/tmp-empty-apis
APP_API_CATALOG_DIR="D:/Work3-py/glorysoft/yms-agent/_artifacts/tmp-empty-apis" python -m app; echo EXIT=$?
rmdir _artifacts/tmp-empty-apis
```

实测输出（节选）：

```text
[FATAL] Prompt 契约资产缺失（目录 D:\Work3-py\glorysoft\yms-agent\_artifacts\tmp-empty-prompts）：agent-system.txt, api-routing-rerank-system.txt, ...（9 个）
EXIT=2

[FATAL] API 目录为空（未找到 *.json）：D:\Work3-py\glorysoft\yms-agent\_artifacts\tmp-empty-apis
EXIT=2
```

### 5.2 API 目录标记检查（A-12）

```bash
python - <<'PY'
import json
d = json.load(open("apis/default-apis.json", encoding="utf-8"))
print("apis:", len(d["apis"]))
for a in d["apis"]:
    if a["name"] in ("sysDashboardSave", "sysDashboardUpdate", "stdfFileSearchSave", "stdfLotInforList"):
        print(a["name"], "workflowOnly=", a.get("workflowOnly"), "workflowName=", a.get("workflowName"))
PY
```

实测输出：

```text
apis: 12
stdfLotInforList workflowOnly= None workflowName= None
stdfFileSearchSave workflowOnly= True workflowName= saveStdfDatasetByQuery
sysDashboardSave workflowOnly= True workflowName= generateDashboardJsonFile
sysDashboardUpdate workflowOnly= True workflowName= generateDashboardJsonFile
```

### 5.3 普通对话（流式，无工具）

```bash
curl -sS -i -N -X POST http://127.0.0.1:18080/api/agent/chat/stream \
  -H 'Content-Type: application/json' \
  -H 'Accept: text/event-stream' \
  -d '{"message":"你好，请用一句话介绍你能做什么","sessionId":"sid-in02-demo"}'

或者

curl -sS -i -N -X POST http://127.0.0.1:18080/api/agent/chat/stream \
  -H 'Content-Type: application/json' \
  -H 'Accept: text/event-stream' \
  -d @_artifacts/tmp/chat_req_body_01.json
```

实测事件序列：`status → session → delta…（多帧）→ done`；`done.answer` 为完整回答；响应头含 `X-Trace-Id`。中文若在终端被转成非 UTF-8 字节而返回 400，请改用 5.5 的 Python 方式（见 IN-01 清单同款说明）。

### 5.4 Redis 不可用降级（B-07 / B-08）

```bash
# 窗口 1
REDIS_URL=redis://127.0.0.1:6399/0 python -m app

# 窗口 2
curl -s -i http://127.0.0.1:18080/actuator/health          # 预期 503，redis=DOWN
curl -sS -N -X POST http://127.0.0.1:18080/api/agent/chat/stream \
  -H 'Content-Type: application/json' -d '{"message":"hello","sessionId":"redis-down"}'
```

实测：启动日志出现 `Redis 不可用，对话记忆降级为空`；`/actuator/health` 返回 503 且 `redis=DOWN`；流式对话仍返回 `status → session → delta… → done`。

### 5.5 `/chat/detail`（同步，C-06 / E-03）

```bash
curl -sS -X POST http://127.0.0.1:18080/api/agent/chat/detail \
  -H 'Content-Type: application/json' \
  -d '{"message":"用一句话解释什么是良率","sessionId":"sid-detail-demo"}'

或者

curl -sS -X POST http://127.0.0.1:18080/api/agent/chat/detail \
  -H 'Content-Type: application/json' \
  -d @_artifacts/tmp/chat_req_body_02.json
```

实测输出（节选）：

```json
{"sessionId":"sid-detail-demo","answer":"良率（yield）是指一批芯片中通过测试的合格品数量占总投入数量的比例，是衡量芯片测试与制造质量的核心指标。","termHit":false,"termHitCount":0,"ragHitCount":0,"citations":[]}
```

### 5.6 错误 Key（401）可读错误（C-07 / C-08）

```bash
# 窗口 1
DEEPSEEK_API_KEY=sk-invalid-key-for-test python -m app

# 窗口 2
curl -sS -N -X POST http://127.0.0.1:18080/api/agent/chat/stream \
  -H 'Content-Type: application/json' -d '{"message":"你好"}'
或者
curl -sS -N -X POST http://127.0.0.1:18080/api/agent/chat/stream \
  -H 'Content-Type: application/json' -d @_artifacts/tmp/chat_req_body_03.json
# 预期：event: status → event: session → event: error {"message":"模型鉴权失败，请检查 DEEPSEEK_API_KEY 配置"}；无 done

curl -s -i -X POST http://127.0.0.1:18080/api/agent/chat/detail \
  -H 'Content-Type: application/json' -d '{"message":"你好"}'
或者
curl -sS -N -X POST http://127.0.0.1:18080/api/agent/chat/detail \
  -H 'Content-Type: application/json' -d @_artifacts/tmp/chat_req_body_03.json
```

实测输出：

```text
# /chat/stream
event: status
data: {"stage":"prepare","message":"正在理解你的问题..."}
event: session
data: {"sessionId":"..."}
event: error
data: {"message":"模型鉴权失败，请检查 DEEPSEEK_API_KEY 配置"}

# /chat/detail
HTTP/1.1 502 Bad Gateway
{"code":"DOWNSTREAM_ERROR","message":"模型鉴权失败，请检查 DEEPSEEK_API_KEY 配置","path":"/api/agent/chat/detail","traceId":"...","timestamp":"2026-12-28T20:51:24+08:00"}
```

### 5.7 模型超时（C-09）

```bash
# 窗口 1
DEEPSEEK_TIMEOUT_SECONDS=0.001 DEEPSEEK_MAX_RETRIES=0 python -m app

# 窗口 2
curl -sS -N -X POST http://127.0.0.1:18080/api/agent/chat/stream \
  -H 'Content-Type: application/json' -d '{"message":"你好"}'
或者
curl -sS -N -X POST http://127.0.0.1:18080/api/agent/chat/stream \
  -H 'Content-Type: application/json' -d @_artifacts/tmp/chat_req_body_03.json

curl -s -i -X POST http://127.0.0.1:18080/api/agent/chat/detail \
  -H 'Content-Type: application/json' -d '{"message":"你好"}'
或者
curl -s -i -X POST http://127.0.0.1:18080/api/agent/chat/detail \
  -H 'Content-Type: application/json' -d @_artifacts/tmp/chat_req_body_03.json
```

实测：流式以 `event: error` + `{"message":"模型响应超时，请稍后重试"}` 结尾（无 `done`）；详情返回 502 `DOWNSTREAM_ERROR`，`message` 含 `超时`。

### 5.8 工具调用 `listAvailableApis`（D-08 / D-09 / D-10）

```bash
curl -sS -N -X POST http://127.0.0.1:18080/api/agent/chat/stream \
  -H 'Content-Type: application/json' \
  -d '{"message":"有哪些可用的接口？请先调用 listAvailableApis 工具查看，再挑一个接口简单说明用途。","sessionId":"sid-tool-demo"}'
或者
curl -sS -N -X POST http://127.0.0.1:18080/api/agent/chat/stream \
  -H 'Content-Type: application/json' \
  -d @_artifacts/tmp/chat_req_body_04.json
```

实测事件顺序：`status → session → tool_call → tool_done → delta… → done`；`tool_call` 为 `{"name":"listAvailableApis","arguments":"{}"}`；`tool_done.result` 为目录文本截断到 500 字符；`done` 的 `answer` 为依据目录生成的文本回答，且**不含** `toolResults` 字段（`listAvailableApis` 为内部工具）。

### 5.9 同 session 两轮不串状态（D-11 / D-12）

```bash
# 第一轮
curl -sS -N -X POST http://127.0.0.1:18080/api/agent/chat/stream \
  -H 'Content-Type: application/json' \
  -d '{"message":"你好，我叫测试员A，请记住我的名字。","sessionId":"sid-in02-demo"}'
或者
curl -sS -N -X POST http://127.0.0.1:18080/api/agent/chat/stream \
  -H 'Content-Type: application/json' \
  -d @_artifacts/tmp/chat_req_body_05.json

# 第二轮
curl -sS -N -X POST http://127.0.0.1:18080/api/agent/chat/stream \
  -H 'Content-Type: application/json' \
  -d '{"message":"我刚才说我叫什么名字？","sessionId":"sid-in02-demo"}'
或者
curl -sS -N -X POST http://127.0.0.1:18080/api/agent/chat/stream \
  -H 'Content-Type: application/json' \
  -d @_artifacts/tmp/chat_req_body_06.json

# 检查 Redis（执行环境：Git Bash，需 .env 中的 Redis 可达；只读检查，不修改数据）
python - <<'PY'
import asyncio
import redis.asyncio as redis
async def main():
    r = redis.Redis.from_url("redis://10.11.1.15:6379/1", protocol=2, socket_connect_timeout=5, socket_timeout=5)
    try:
        print("exists:", await r.exists("agent:chat:memory:sid-in02-demo"))
    finally:
        await r.close()
asyncio.run(main())
PY
```

实测：第一轮回答能复述“测试员A”；第二轮回答“你在这条对话里还没有告诉过我你的名字”（不继承第一轮内容，符合 BR-CHAT-003 每轮清空记忆）；两轮结束 Redis 中该 Key 不存在（`exists: 0`）。
> 若你的 `.env` 使用其他 Redis 地址或 db，请把上面脚本中的 URL 改成与 `.env` 的 `REDIS_URL` 一致。

### 5.10 14 个未实现端点仍为 501（E-01）

```bash
for ep in \
  "GET /api/agent/rag/stats" "GET /api/agent/rag/retrieve" \
  "GET /api/agent/apis/stats" "GET /api/agent/terms/stats" \
  "GET /api/agent/terms/rules/stats" "GET /api/agent/terms/enrich" \
  "GET /api/agent/files/local" \
  "POST /api/agent/rag/reindex" "POST /api/agent/apis/reload" \
  "POST /api/agent/terms/reload" "POST /api/agent/terms/rules/reload" \
  "POST /api/agent/terms/upsert" "POST /api/agent/terms/learn" \
  "POST /api/agent/terms/batch-upsert"; do
  method=${ep%% *}; path=${ep#* }
  if [ "$method" = "POST" ]; then
    code=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -d '{}' "http://127.0.0.1:18080$path")
  else
    code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:18080$path")
  fi
  echo "$path -> $code"
done
```

实测输出（14 行全部 501）：

```text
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

### 5.11 自动化结果

```text
python -m pytest -q                 → 112 passed
python -m pytest --cov=app          → TOTAL 1440 statements, 104 missed, 93%
python -m ruff check app tests scripts → All checks passed!
python scripts/verify_env.py        → [OK] Prompt 资产：9 个；[OK] API 目录：12 个（可见 12 个）；运行凭据 [OK]
```

---

## 6. 本轮实现说明与已知偏差（需验证人知悉）

1. **契约资产来自 Java 源仓库**：`assets/prompts/*.txt`（9 个）与 `apis/default-apis.json`（12 个）从 `D:\Work1-idea\glorysoft\agent\src\main\resources\` 复制。按 SRS 3.6，`sysDashboardSave`/`sysDashboardUpdate` 在源 JSON 中未标 `workflowOnly`，本仓库已补 `workflowOnly=true`、`workflowName=generateDashboardJsonFile`（Java 运行期由工作流绕过，Python 按 SRS 固化）。
2. **IN-02 工具只有 `listAvailableApis`**：技术方案 6.2 的“流式工具循环 + 前 200 字符缓冲 + 8 轮上限 + `tool_call`/`tool_done` 截断 500 字符”已实现；`callHttpApi`/`searchRelevantApis`/`retrieveKnowledgeContext` 等工具在 IN-03/04 接入。`listAvailableApis` 的结果仅用于模型决策，不写入 `done.toolResults`（对照 Java 的 `NON_REUSABLE_TOOL_NAMES`）。
3. **工具结果压缩**：IN-02 仅做 12,000 字符截断（`truncate_model_visible`）；技术方案 BR-QUERY-007 的 20 字段/5 数组项/600 字符串/深度 4 压缩在 IN-03 随 `callHttpApi` 一并实现。
4. **`/chat/detail` 超时与错误**：总超时 120s（`LLM_DETAIL_TIMEOUT_SECONDS`），超时或模型错误统一 502 `DOWNSTREAM_ERROR`（可读中文消息）；流式总超时 300s（`LLM_STREAM_TIMEOUT_SECONDS`），超时发 `error` 不发 `done`。注意 `detail` 目前直接返回 `ChatDetailResult`（未包一层），与 SRS 3.2 一致。
5. **Redis 记忆**：Key `agent:chat:memory:<sessionId>`，每轮开始/结束 `DEL`；本轮对话内记忆不参与构建模型消息（每轮清空），与 SRS FR-CHAT-004“不依赖模型记忆实现多轮”一致。Redis 不可用时所有记忆读写 WARN 并降级为空，不影响对话；`/actuator/health` 的 `redis` 为真实 PING，故障时整体 `DOWN` 并返回 503。
6. **健康组件**：IN-02 仅注册 `redis`；`db`/`minio`/`llm`/`rag` 保持 `UNKNOWN`，不伪造 `UP`。`llm` 不做主动探活以免消耗 token，模型故障由对话请求的错误映射体现。
7. **启动校验**：`python -m app` 在启动前校验运行凭据（`DEEPSEEK_API_KEY`/`DEEPSEEK_BASE_URL`、`REDIS_URL`，缺失退出码 2）与 Prompt/API 契约资产（缺失/非法退出码 2）；经 `uvicorn` 直接启动时由 lifespan 抛错使启动失败（退出码 3）。
8. **国内 Redis 5.0.14**：本机开发环境 Redis 为 5.0.14 且经代理，不支持 RESP3；`create_redis_client` 固定 `protocol=2`，使用 `.env` 中的 db 1 与 Java 版 db 0 隔离。
9. **`thinking` 事件**：仅当模型返回 `reasoning_content` 时发送；`deepseek-chat` 默认不返回，故普通对话事件为 `status → session → delta… → done`（不含 `thinking`），符合“可选”契约。
10. **`toolResults` 字段**：`done` 中仅当存在用户可见工具结果时输出，形如 `[{apiName, params, response}]`（对照 Java `ChatToolResult`）；IN-02 的 `listAvailableApis` 不进入该字段。
11. **未接入短路链/RAG/术语**：`termHit`/`termHitCount`/`ragHitCount`/`citations` 恒为默认值（`false`/`0`/`0`/`[]`）；`ResponseMode` 固定 `TEXT_ONLY`。短路链与路由在 IN-03+ 接入。
12. **执行环境**：本清单全部命令均以 **Git Bash** 为准并已逐条实测；若改用 PowerShell，行内环境变量需写 `$env:X='v'; python -m app`，curl 需写 `curl.exe` 且 JSON 双引号转义为 `\"`。

---

## 7. 失败回传模板

验证不通过时，请回传以下信息（缺项会导致无法定位）：

```text
用例编号：D-08
操作命令（Git Bash）：curl -sS -N -X POST http://127.0.0.1:18080/api/agent/chat/stream -H 'Content-Type: application/json' -d '{"message":"有哪些可用的接口？"}'
实际输出：
<粘贴完整 SSE 片段或 HTTP 响应>

预期：先 tool_call 后 tool_done，再 delta…→ done
日志 traceId：<响应头 X-Trace-Id>
服务端日志：
<粘贴 _artifacts/var/server.log 中同一 traceId 的相邻行>

环境：Windows 11 / Python 3.12.16 / APP_ENV=dev / 启动方式：python -m app
备注：<是否可稳定复现、是否仅特定消息触发>
```

---

## 8. 验证结论

| 项 | 结果 |
|---|---|
| A 环境、配置与启动（16 项） | ☐ 通过 ☐ 不通过 |
| B 健康检查、Trace 与日志（9 项） | ☐ 通过 ☐ 不通过 |
| C 统一错误与输入校验（9 项） | ☐ 通过 ☐ 不通过 |
| D SSE 契约（12 项） | ☐ 通过 ☐ 不通过 |
| E 端点与占位（5 项） | ☐ 通过 ☐ 不通过 |
| F 自动化质量门（5 项） | ☐ 通过 ☐ 不通过 |

- 验证人：__________
- 验证日期：__________
- 结论：☐ 通过，可进入 IN-03　☐ 有条件通过（问题记录在第 7 节）　☐ 不通过
- 遗留问题：

| 编号 | 问题 | 影响 | 处理计划 |
|---|---|---|---|
| | | | |

---

## 9. 通过后下一步（IN-03 预告）

- 术语归一（`app/term/*`）与 API 目录管理端点（`/apis/reload`、`/apis/stats`）。
- API 召回/重排/融合、决策门控、参数抽取与合并、时间范围。
- 12 个下游工具（`callHttpApi` 等）与文件响应（MinIO/本地）。
- 三条确定性短路链（续问、单轮 STDF、看板直出）接入 `/chat/stream`。
- 产出 `docs/iterations/IN-03-verify.md` 人工验证清单。

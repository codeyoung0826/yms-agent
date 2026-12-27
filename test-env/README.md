# YMS Agent 本地测试环境（Mock）

> 所属 PRD：`PRD-YMS-Agent-v0.1.md`
> 版本：v0.1.1
> 保密等级：一般
>
> **用途**：为 Python 重构提供 12 个 YMS 下游接口的本地契约联调环境，以及 PostgreSQL/pgvector、Redis、MinIO 依赖。
>
> **限制**：Mock 返回合成数据，只用于流程/契约测试，不用于准确率、性能、真实业务验收。真实联调仍需业务提供测试环境、账号与网络。

## 1. 目录

```text
test-env/
├─ docker-compose.yml   # PostgreSQL+pgvector / Redis / MinIO
├─ requirements.txt     # mock 服务依赖
├─ mock_downstream.py   # 12 个下游接口 mock
└─ README.md
```

## 2. 启动依赖

需要 Docker Desktop / Docker Engine。

```bash
cd 2155/test-env
docker compose up -d
docker compose ps
```

默认端口（仅绑定 `127.0.0.1`）：

| 服务 | 端口 | 账号 |
|---|---|---|
| PostgreSQL | 5432 | postgres / postgres，库 `ymswell_pg` |
| Redis | 6379 | 无 |
| MinIO S3 | 9000 | minioadmin / minioadmin |
| MinIO Console | 9001 | minioadmin / minioadmin |

> 生产不得使用这些默认凭证；本文件仅用于本地测试。

## 3. 启动 Mock 下游

```bash
cd 2155/test-env
python -m venv .venv
# Windows Git Bash
source .venv/Scripts/activate
# macOS/Linux
# source .venv/bin/activate

pip install -r requirements.txt
uvicorn mock_downstream:app --host 127.0.0.1 --port 8080
```

健康检查：

```bash
curl http://127.0.0.1:8080/health
```

## 4. 配置 Python Agent

已提供 `.env.example`，复制为 `.env` 后使用：

```bash
cp .env.example .env
```

关键值：

| 变量 | 值 | 来源 |
|---|---|---|
| `YMS_BASE_URL` | `http://localhost:8080` | `application.yml` 的 `downstream.yms-base-url` |
| `MOCK_YMS_BASE_URL` | `http://127.0.0.1:8080` | 本地 mock |
| `POSTGRES_DSN` | `postgresql://postgres:${POSTGRES_PASSWORD}@127.0.0.1:5432/ymswell_pg` | 本地 mock 依赖 |
| `REDIS_URL` | `redis://127.0.0.1:6379/0` | 本地 mock 依赖 |
| `MINIO_ENDPOINT` | `http://127.0.0.1:9000` | 本地 mock 依赖 |

> `YMS_BASE_URL=http://localhost:8080` 是现有配置值，不一定是可用的测试环境；联调前用 curl 确认可达。现有开发环境的 PG/Redis/MinIO 地址（`10.11.1.15`）已作为注释写在 `.env.example` 中。

## 5. 12 个 Mock 接口

| 名称 | 方法 | 路径 | Mock 返回 |
|---|---|---|---|
| `yieldStackedBarChart` | POST | `/yms/analysis/yield/stackedBarChart` | 两组良率堆叠数据 |
| `yieldExport` | POST | `/yms/analysis/yield/export` | 占位 xlsx 字节 |
| `yieldBoxPlot` | POST | `/yms/analysis/yield/boxPlot` | 两组箱线统计 |
| `stdfLotInforList` | POST | `/yms/stdf/stdfLotInfor/list` | 3 条 STDF 记录，支持 current/size |
| `stdfFileSearchSave` | POST | `/yms/stdf/fileSearch/save` | 回显 id/name/recordCount |
| `stdfFileSearchList` | POST | `/yms/stdf/fileSearch/list` | 1 个数据集 |
| `stdfFileSearchInfo` | GET | `/yms/stdf/fileSearch/info/{id}` | 数据集详情 + 3 条明细 |
| `analysisFilterCondition` | POST | `/yms/analysis/filter/filterCondition` | sbin/hbin/sites |
| `analysisFilterTestItem` | POST | `/yms/analysis/filter/testItem` | 3 个测试项 |
| `sysDashboardSave` | POST | `/yms/sys/dashboard/save` | id=5001 |
| `sysDashboardDetail` | GET | `/yms/sys/dashboard/detail/{id}` | 空看板 layout |
| `sysDashboardUpdate` | POST | `/yms/sys/dashboard/update` | 回显 id/name |

## 6. 常用 curl

```bash
# STDF 列表
curl -s -X POST http://127.0.0.1:8080/yms/stdf/stdfLotInfor/list \
  -H 'Content-Type: application/json' \
  -d '{"current":1,"size":10,"lotId":"N20L28"}'

# 数据集详情
curl -s http://127.0.0.1:8080/yms/stdf/fileSearch/info/9001

# 保存数据集
curl -s -X POST http://127.0.0.1:8080/yms/stdf/fileSearch/save \
  -H 'Content-Type: application/json' \
  -d '{"searchPoolName":"mock-dataset","dataFrom":"SYS","details":[{"stdfSeq":1}]}'

# 良率导出（文件）
curl -s -D - -o /tmp/mock-yield.xlsx -X POST \
  http://127.0.0.1:8080/yms/analysis/yield/export \
  -H 'Content-Type: application/json' -d '{"type":"yield","binType":"1"}'
```

## 7. 故障注入

通过环境变量启动 Mock：

```bash
# 每个请求延迟 800ms
MOCK_DELAY_MS=800 uvicorn mock_downstream:app --host 127.0.0.1 --port 8080

# 所有请求返回 500
MOCK_FAIL_MODE=500 uvicorn mock_downstream:app --host 127.0.0.1 --port 8080

# 所有请求挂起 60s（测试超时/熔断）
MOCK_FAIL_MODE=timeout uvicorn mock_downstream:app --host 127.0.0.1 --port 8080

# 要求 Authorization
MOCK_REQUIRE_AUTH=1 uvicorn mock_downstream:app --host 127.0.0.1 --port 8080
```

## 8. 与 PRD 契约的对应

| PRD 契约 | Mock 位置 |
|---|---|
| 12 个下游 API | `mock_downstream.py` 的路由 |
| 文件响应 `responseType=FILE` | `/yms/analysis/yield/export` 返回附件 |
| 数据集保存载荷 | `/yms/stdf/fileSearch/save` 读取 `searchPoolName`/`dataFrom`/`details` |
| 看板保存/详情/更新 | `/yms/sys/dashboard/*` |
| 测试项绑定 | `/yms/analysis/filter/testItem` 返回 `testItemId/testName/testNo` |
| 下游错误 | `MOCK_FAIL_MODE=500` |
| 下游超时 | `MOCK_FAIL_MODE=timeout` |

## 9. 注意事项

1. Mock 的 xlsx 不是有效 Excel 文件，只验证文件下载链路。
2. Mock 数据固定，不能用于验证真实查询准确率。
3. Mock 不校验参数合法性；参数校验应由 Agent 侧测试覆盖。
4. 不要在生产或公网暴露 Mock 服务端口。
5. 测试结束执行 `docker compose down -v` 清理数据卷。
6. 真实下游联调前，必须获得业务提供的测试账号、网络与数据权限。

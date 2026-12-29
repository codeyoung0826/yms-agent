# YMS Agent Python 重构 · 环境搭建手册

> 版本：v1.0
> 日期：2026-12-23
> 需求依据：`../prd/FINAL-SRS-YMS-Agent-v1.0.md`（下称“SRS”）
> 项目名称：`yms-agent`
> 项目根目录：`D:\Work3-py\glorysoft\yms-agent`
> 适用读者：开发、测试、运维
> 目标：从零搭出“可启动、可联调、可验收”的本地开发环境与 Linux 测试/生产环境

---

## 0. 先读这一页

### 0.1 本手册解决什么

本手册只做一件事：把 SRS 依赖的运行时全部装好、连好、验好。

```text
Python 3.12 应用（127.0.0.1:18080）
├─ PostgreSQL 16 + pgvector   RAG 分段、术语、规则
├─ Redis 7                    对话记忆、术语缓存
├─ MinIO                      知识库 knowledge、导出 agent-export
├─ DeepSeek API               意图、抽取、重排、回答
├─ YMS 下游 12 接口            业务数据（开发期用 mock）
└─ Nginx 443                  测试/生产入口，仅反代 127.0.0.1:18080
```

### 0.2 三个环境

| 环境 | 典型位置 | 用途 | 下游 | 入口 |
|---|---|---|---|---|
| 本地开发 `dev` | 个人 Windows 11 | 编码、单测、契约联调 | `2155/test-env` mock | 直连 `127.0.0.1:18080` |
| 集成测试 `test` | Linux 虚机 `<TEST_HOST>` | 联调、回归、验收 | mock 或测试 YMS | Nginx `https://<DOMAIN>` |
| 生产 `prod` | Linux 虚机 `<PROD_HOST>` | 正式使用 | 真实 YMS | Nginx `https://<DOMAIN>` |

> `<TEST_HOST>`、`<PROD_HOST>`、`<DOMAIN>`、`<CERT>`、`<KEY>` 为占位符。网络方案参考 `../prd/network-isolation-plan.md` 与 `../external-actions/`，不要照抄示例密码。

### 0.3 命令约定

- Windows 使用 **Git Bash**；Linux 使用 **bash**。
- 标注 `Windows` / `Linux` 的命令不要混用。
- 每个步骤末尾有 **完成标志**；不通过不要进入下一步。
- 文中变量名是开发基线；技术方案定稿后若调整，以 `02-technical-design.md` 为准。
- 所有密码、Key、证书私钥不进 Git。

### 0.4 本手册不做什么

- 不编译 Java 版本；Java 代码只作为行为参考。
- 不迁移旧数据；RAG 索引重建，术语/规则重新导入。
- 不实现登录鉴权；安全边界靠 Nginx + 网络隔离。
- 不申请真实下游账号、证书、安全组；这些是外部动作，见 `../external-actions/`。

---

## 1. 环境矩阵与端口

### 1.1 端口规划

| 服务 | 监听地址 | 端口 | 谁访问 | 是否对外 |
|---|---|---|---|---|
| Python 应用 | `127.0.0.1` | `18080` | Nginx、本机运维 | 否 |
| 下游 mock | `127.0.0.1` | `8080` | Python 应用 | 否 |
| PostgreSQL | `127.0.0.1` | `5432` | Python 应用 | 否 |
| Redis | `127.0.0.1` | `6379` | Python 应用 | 否 |
| MinIO S3 | `127.0.0.1` | `9000` | Python 应用 | 否 |
| MinIO Console | `127.0.0.1` | `9001` | 管理员 | 否 |
| Nginx | `0.0.0.0` | `443` | 办公网/VPN | 是 |
| SSH | `0.0.0.0` | `22` | 管理员网段 | 受限 |

> **硬约束**：应用只监听 `127.0.0.1:18080`；数据端口不暴露到办公网。Nginx 是唯一入口。

### 1.2 软件版本

| 软件 | 最低版本 | 说明 |
|---|---|---|
| Python | 3.12 | 本地用 Conda 沙箱 `yms_agent`；服务器可用系统 Python 3.11+ |
| uv | 0.5+ | 可选：Linux 服务器/备选包管理；本地 Windows 统一用 conda + pip |
| PostgreSQL | 16 | 必须带 pgvector |
| pgvector | 0.7+ | `vector(512)` |
| Redis | 7 | 单实例 |
| MinIO | 2025 稳定版 | 不使用 `latest` 上生产 |
| Nginx | 1.24+ | TLS、SSE 反代 |
| Docker | 24+ / Desktop 4.x | 本地依赖；服务器可选 |
| Git | 2.40+ |  |

### 1.3 资源建议

| 环境 | CPU | 内存 | 磁盘 | 说明 |
|---|---|---|---|---|
| 本地开发 | 4 核 | 8 GB | 50 GB 空闲 | PyTorch + 模型约 2–3 GB |
| 测试 | 8 核 | 16 GB | 200 GB SSD | CPU 推理 embedding、PG 索引 |
| 生产 | 8 核 | 16 GB | 200 GB SSD | 并发高时 16 核/32 GB |

> bge-small-zh-v1.5 是 CPU 可跑的小模型，但 `sentence-transformers` 会加载 PyTorch，内存不要按“小模型”估算。

### 1.4 网络要求

| 方向 | 源 | 目标 | 端口 | 用途 |
|---|---|---|---|---|
| 入站 | 办公网 `192.168.0.0/24` | 应用主机 | 443 | 使用系统 |
| 入站 | VPN `192.168.2.0/24` | 应用主机 | 443 | 使用系统 |
| 入站 | 管理员 `10.11.1.0/24` | 应用主机 | 22 | 运维 |
| 出站 | 应用主机 | `api.deepseek.com` | 443 | 模型调用 |
| 出站 | 应用主机 | YMS 下游 | 按实际 | 业务接口 |
| 出站 | 应用主机 | 数据主机 | 5432/6379/9000 | 依赖 |

若出站被拦，DeepSeek 不可用；需要在技术方案中确定代理或内网转发，不要假设“能上网”。

---

## 2. 本地开发环境（Windows 11）

### 2.1 安装基础工具

Windows 本地开发统一采用 **Conda 沙箱**：名称 `yms_agent`，Python 3.12，解释器 `C:\Users\Glory\anaconda3\envs\yms_agent\python.exe`。不要在项目内使用 `.venv`、`uv venv` 或 `py -3.12` 混搭。

需要安装：

- Git：<https://git-scm.com/download/win>
- Anaconda 或 Miniconda：<https://www.anaconda.com/download>（本机已有 `C:\Users\Glory\anaconda3`）
- Docker Desktop：见 2.2

验证：

```bash
git --version
source /c/Users/Glory/anaconda3/etc/profile.d/conda.sh   # Git Bash 每次执行；PowerShell/CMD 用 conda init
conda --version
```

**Windows 注意**：

1. Git Bash 里 `python` 可能指向 Windows Store 的占位程序；激活 `yms_agent` 后用 `which python` 确认路径。
2. PowerShell/CMD 使用 Anaconda Prompt 或 `conda init` 后的终端。
3. 终端中文乱码时执行 `chcp.com 65001`。

**完成标志**：`git --version` 与 `conda --version` 都有输出。

### 2.2 安装 Docker Desktop

1. 启用 WSL2：管理员 PowerShell 执行 `wsl --install`，重启。
2. 安装 Docker Desktop：<https://www.docker.com/products/docker-desktop/>
3. 启动 Docker Desktop，确认左下角引擎为 Running。

验证：

```bash
docker version
docker compose version
docker run --rm hello-world
```

**完成标志**：`hello-world` 正常退出。

> 若公司禁止 Docker：可改用本机安装 PostgreSQL/Redis/MinIO，或使用现有开发依赖 `10.11.1.15`（见 `../test-env/.env.example` 注释）。但本地 mock 与数据隔离会变差，优先争取 Docker。

### 2.3 建立代码目录

Java 代码与 Python 代码分仓、分目录，互不覆盖。固定约定：

| 项 | 路径 |
|---|---|
| 项目名称 | `yms-agent` |
| Python 项目根目录 | `D:\Work3-py\glorysoft\yms-agent` |
| Java 参考代码 | `D:\Work1-idea\glorysoft\agent`（只读） |
| 需求/开发文档 | `D:\Work1-idea\glorysoft\agent\2155` |

```text
D:\Work1-idea\glorysoft\agent\
├─ src\...                     Java 原项目（只读参考）
└─ 2155\
   ├─ prd\                     需求文档
   ├─ test-env\                mock 与依赖
   └─ dev\                     开发文档（本手册）

D:\Work3-py\glorysoft\yms-agent\   Python 新工程（唯一代码根目录）
├─ app\
├─ tests\
├─ migrations\
├─ assets\
│  ├─ prompts\
│  └─ models\
├─ apis\
├─ terms\
├─ templates\dashboard\
└─ scripts\
```

创建目录：

```bash
mkdir -p /d/Work3-py/glorysoft/yms-agent/{app,tests,migrations,assets/prompts,assets/models,apis,terms,templates/dashboard,scripts}
```

**完成标志**：`ls /d/Work3-py/glorysoft/yms-agent` 能看到上述目录。

### 2.3.1 创建 Conda 沙箱与 PyCharm 解释器

**PowerShell / CMD / Anaconda Prompt**：

```bat
conda create -n yms_agent python=3.12 -y
conda activate yms_agent
python --version
where python
```

**Git Bash**：

```bash
source /c/Users/Glory/anaconda3/etc/profile.d/conda.sh
conda create -n yms_agent python=3.12 -y
conda activate yms_agent
python --version
which python
```

期望：

```text
Python 3.12.x
C:\Users\Glory\anaconda3\envs\yms_agent\python.exe
```

PyCharm 绑定：`Settings > Project: yms-agent > Python Interpreter > Add Interpreter > Add Local Interpreter > Conda Environment > Existing environment`，选择 `C:\Users\Glory\anaconda3\envs\yms_agent\python.exe`。

说明：

- 若默认源较慢，改用 `conda create -n yms_agent -c conda-forge python=3.12 -y`。
- 一个项目只保留 `yms_agent` 一个沙箱；不要创建 `.venv`。
- 详细步骤、验收与常见问题见 `D:\Work3-py\glorysoft\yms-agent\docs\00-handoff.md` 2.5。

**完成标志**：`conda run -n yms_agent python --version` 为 3.12.x；PyCharm 解释器指向 `yms_agent`。

### 2.4 启动本地依赖

```bash
cd /d/Work1-idea/glorysoft/agent/2155/test-env
docker compose up -d
docker compose ps
```

期望三个容器 `running`/`healthy`：

| 容器 | 端口 |
|---|---|
| `yms-test-postgres` | `127.0.0.1:5432` |
| `yms-test-redis` | `127.0.0.1:6379` |
| `yms-test-minio` | `127.0.0.1:9000/9001` |

**完成标志**：`docker compose ps` 中 PostgreSQL 为 `healthy`，Redis 为 `healthy`。

> 端口冲突时，修改 `docker-compose.yml` 的宿主端口（如 `55432:5432`），并同步修改 `.env`。不要直接杀掉本机已有服务。

### 2.5 初始化 PostgreSQL 与 pgvector

确认镜像带 pgvector：

```bash
docker exec -it yms-test-postgres \
  psql -U postgres -d ymswell_pg \
  -c "CREATE EXTENSION IF NOT EXISTS vector;"

docker exec -it yms-test-postgres \
  psql -U postgres -d ymswell_pg \
  -c "CREATE EXTENSION IF NOT EXISTS pg_trgm;"
```

验证扩展与向量类型：

```bash
docker exec -it yms-test-postgres \
  psql -U postgres -d ymswell_pg \
  -c "SELECT extname, extversion FROM pg_extension WHERE extname IN ('vector','pg_trgm');"

docker exec -it yms-test-postgres \
  psql -U postgres -d ymswell_pg \
  -c "SELECT '[1,2,3]'::vector;"
```

期望：返回 `vector` 与 `pg_trgm` 两行版本号，`[1,2,3]` 正常。

**说明**：

- 本步骤只装扩展；`agent_rag_segment`、术语表等由应用迁移创建，见技术方案。
- `pg_trgm` 是 RAG 中文词法通道的依赖（决策 D-07 O-03），必须启用。
- 本地沿用 `postgres/postgres` 即可；测试/生产必须建独立应用账号。
- 如果 `CREATE EXTENSION` 报 “could not open extension control file”，说明用了普通 `postgres:16` 镜像，换回 `pgvector/pgvector:pg16`。

**完成标志**：`vector`、`pg_trgm` 扩展版本可查，`vector` 类型可用。

### 2.6 验证 Redis

```bash
docker exec -it yms-test-redis redis-cli ping
```

期望：`PONG`。

**完成标志**：返回 `PONG`。

### 2.7 创建 MinIO 桶

1. 浏览器打开 <http://127.0.0.1:9001>。
2. 账号 `minioadmin` / `minioadmin`（仅本地）。
3. 创建两个桶：
   - `knowledge`：知识文档
   - `agent-export`：导出文件，路径前缀 `exports/`

本地可不配生命周期；测试/生产必须给 `agent-export` 配 3 天过期（见 4.5）。

**完成标志**：两个桶在 Console 可见，`knowledge` 可上传一个测试文件。

### 2.8 准备 embedding 模型

模型：`BAAI/bge-small-zh-v1.5`，输出 **512 维**，最大输入 512 token。

#### 方式 A：ModelScope（国内推荐）

```bash
conda activate yms_agent
python -m pip install modelscope
modelscope download --model BAAI/bge-small-zh-v1.5 \
  --local_dir /d/Work3-py/glorysoft/yms-agent/assets/models/bge-small-zh-v1.5
```

#### 方式 B：Hugging Face

```bash
conda activate yms_agent
python -m pip install huggingface_hub
huggingface-cli download BAAI/bge-small-zh-v1.5 \
  --local-dir /d/Work3-py/glorysoft/yms-agent/assets/models/bge-small-zh-v1.5
```

#### 方式 C：离线包

在可联网机器下载完整目录后打包，复制到目标机：

```bash
tar -czf bge-small-zh-v1.5.tar.gz bge-small-zh-v1.5
sha256sum bge-small-zh-v1.5.tar.gz > bge-small-zh-v1.5.tar.gz.sha256
```

目标机校验后解压到 `assets/models/bge-small-zh-v1.5`。

#### 验证模型

先安装运行依赖（技术方案会给出完整 `requirements.txt`，最小验证只需）：

```bash
conda activate yms_agent
python -m pip install torch sentence-transformers
python - <<'PY'
from sentence_transformers import SentenceTransformer
p = r"D:\Work3-py\glorysoft\yms-agent\assets\models\bge-small-zh-v1.5"
m = SentenceTransformer(p, device="cpu")
v = m.encode(["良率测试"], normalize_embeddings=True)
print(v.shape)
PY
```

期望：`(1, 512)`。

**完成标志**：输出 `(1, 512)`，且断网后仍能加载（本地路径不触发下载）。

> Linux 服务器建议装 CPU 版 PyTorch，避免拉取 CUDA 依赖：
> `python -m pip install torch --index-url https://download.pytorch.org/whl/cpu`
> 然后再装其余依赖。

### 2.9 配置 DeepSeek

1. 在 DeepSeek 开放平台创建 API Key。
2. 不要写入代码或提交 Git；放到 `.env` 或系统环境变量。
3. 验证连通性：

```bash
export DEEPSEEK_API_KEY='<YOUR_KEY>'
curl -sS https://api.deepseek.com/v1/chat/completions \
  -H "Authorization: Bearer $DEEPSEEK_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"deepseek-chat","messages":[{"role":"user","content":"ping"}],"max_tokens":8,"temperature":0}'
```

期望：返回 JSON 中含 `choices`。

常见结果：

| 结果 | 原因 |
|---|---|
| `401` | Key 错误/未生效 |
| `402` | 余额不足 |
| 超时 | 出站网络被拦，需要代理或放通 `api.deepseek.com:443` |
| `429` | 限流，降低并发或稍后重试 |

**完成标志**：curl 返回 `choices`。

### 2.10 启动下游 mock

```bash
cd /d/Work3-py/glorysoft/yms-agent/test-env
conda activate yms_agent
python -m pip install -r requirements.txt
python -m uvicorn mock_downstream:app --host 127.0.0.1 --port 8080
```

另开终端验证：

```bash
curl -s http://127.0.0.1:8080/health
curl -s -X POST http://127.0.0.1:8080/yms/stdf/stdfLotInfor/list \
  -H 'Content-Type: application/json' \
  -d '{"current":1,"size":10,"lotId":"N20L28"}'
```

期望：健康检查 200；列表返回 3 条合成记录。

**完成标志**：两个 curl 都有正常 JSON。

> mock 只验证契约与流程，不验证真实业务准确率。真实联调需要测试 YMS 地址与账号。

### 2.11 应用配置与启动（技术方案落地后）

技术方案会给出 `yms-agent/.env.example` 与依赖清单。首次启动按下面执行：

```bash
cd /d/Work3-py/glorysoft/yms-agent
conda activate yms_agent
cp .env.example .env
# 编辑 .env：填 DeepSeek Key、确认 PG/Redis/MinIO、YMS_BASE_URL=http://127.0.0.1:8080
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 18080 --reload --workers 1
```

验证：

```bash
curl -s http://127.0.0.1:18080/actuator/health
curl -s http://127.0.0.1:18080/apis/stats
```

> `--workers 1` 是硬要求，不能开多 worker；`--reload` 只用于本地。

**完成标志**：健康检查 200；API 统计返回 12。

---

## 3. 本地环境验收

在进入技术方案/编码前，逐项打勾：

| # | 检查 | 命令/操作 | 期望 |
|---|---|---|---|
| 1 | Python | `conda run -n yms_agent python --version` | 3.12.x；PyCharm 解释器为 `yms_agent` |
| 2 | Docker | `docker version` | Client/Server 都有 |
| 3 | 依赖容器 | `docker compose ps` | PG/Redis healthy，MinIO running |
| 4 | pgvector | `SELECT extversion ...` | 有版本号 |
| 5 | Redis | `redis-cli ping` | PONG |
| 6 | MinIO 桶 | Console | `knowledge`、`agent-export` |
| 7 | 模型 | 编码测试 | `(1, 512)` |
| 8 | DeepSeek | curl chat | 含 `choices` |
| 9 | Mock | `/health` + 列表 | 200/3 条 |
| 10 | 应用健康 | `/actuator/health` | 200 |
| 11 | API 目录 | `/apis/stats` | `apiCount=12` |
| 12 | SSE | `curl -N` 调 `/chat/stream` | 有 `session`/`delta`/`done` |

第 10–12 项在应用骨架完成前无法通过，属于 IN-01/IN-02 的验收内容；环境搭建阶段先完成 1–9。

---

## 4. 测试/生产服务器（Linux）

### 4.1 系统初始化

以 Ubuntu 22.04 LTS 为例：

```bash
sudo apt update
sudo apt upgrade -y
sudo timedatectl set-timezone Asia/Shanghai
sudo timedatectl set-ntp true

sudo useradd -r -m -d /opt/yms-agent -s /bin/bash yms
sudo mkdir -p /opt/yms-agent/{app,assets,logs,run}
sudo mkdir -p /data/{postgres,redis,minio,exports}
sudo chown -R yms:yms /opt/yms-agent /data
```

文件句柄：

```bash
sudo tee /etc/security/limits.d/yms-agent.conf >/dev/null <<'EOF'
yms soft nofile 65535
yms hard nofile 65535
EOF
```

**完成标志**：`timedatectl` 显示 `System clock synchronized: yes`；`/opt/yms-agent` 属主为 `yms`。

### 4.2 安装 Python 3.12 与 uv

```bash
sudo apt install -y python3.12 python3.12-venv python3.12-dev build-essential libpq-dev
```

若发行版没有 3.12，使用 deadsnakes 或 uv 自带 Python：

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source "$HOME/.local/bin/env"
uv python install 3.12
```

> 企业环境若不允许执行远程安装脚本，改为离线安装 uv 二进制，或使用系统 Python 3.11 + venv；SRS 要求 Python 3.11+。

创建虚拟环境：

```bash
sudo -u yms -H bash -c '
  cd /opt/yms-agent/app
  uv venv --python 3.12 /opt/yms-agent/.venv
'
```

**完成标志**：`/opt/yms-agent/.venv/bin/python --version` 为 3.12.x。

### 4.3 PostgreSQL 16 + pgvector

有三种方式，按现场条件选一种。

#### 方式 A：使用现有 PostgreSQL（优先）

向 DBA 申请：

| 项 | 要求 |
|---|---|
| 地址 | `<PG_HOST>:5432` |
| 库 | `ymswell_pg`（或新建专库） |
| 账号 | `yms_agent`，仅应用主机可连 |
| 扩展 | 允许 `CREATE EXTENSION vector` |
| 编码 | UTF8 |
| 时区 | Asia/Shanghai |

验证：

```bash
psql "postgresql://yms_agent:<PASSWORD>@<PG_HOST>:5432/ymswell_pg" \
  -c "SELECT extversion FROM pg_extension WHERE extname='vector';"
```

#### 方式 B：本机 Docker（推荐自建时使用）

`/opt/yms-agent/deploy/docker-compose.yml`：

```yaml
services:
  postgres:
    image: pgvector/pgvector:pg16
    container_name: yms-postgres
    restart: unless-stopped
    environment:
      POSTGRES_DB: ymswell_pg
      POSTGRES_USER: yms_agent
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
      TZ: Asia/Shanghai
    ports:
      - "127.0.0.1:5432:5432"
    volumes:
      - /data/postgres:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U yms_agent -d ymswell_pg"]
      interval: 10s
      timeout: 5s
      retries: 12
```

启动后建扩展（需要超级用户；容器内 `yms_agent` 是超级用户）：

```bash
docker exec -it yms-postgres \
  psql -U yms_agent -d ymswell_pg \
  -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

#### 方式 C：本机原生安装

```bash
sudo apt install -y postgresql-16 postgresql-16-pgvector
sudo systemctl enable --now postgresql
```

建库建号：

```bash
sudo -u postgres psql <<'SQL'
CREATE USER yms_agent WITH PASSWORD '<PASSWORD>';
CREATE DATABASE ymswell_pg OWNER yms_agent ENCODING 'UTF8';
\c ymswell_pg
CREATE EXTENSION IF NOT EXISTS vector;
SQL
```

**完成标志**：应用账号能连库，`vector` 扩展版本可查。

### 4.4 Redis 7

#### 方式 A：使用现有 Redis

申请独立 DB（如 `/0`）与密码，确认 `bind` 仅内网、`protected-mode yes`。连接串：

```text
redis://:<PASSWORD>@<REDIS_HOST>:6379/0
```

#### 方式 B：本机 Docker

```yaml
services:
  redis:
    image: redis:7
    container_name: yms-redis
    restart: unless-stopped
    command:
      - redis-server
      - --bind
      - 127.0.0.1
      - --port
      - "6379"
      - --requirepass
      - ${REDIS_PASSWORD}
      - --appendonly
      - "yes"
      - --appendfsync
      - everysec
      - --maxmemory
      - 1gb
      - --maxmemory-policy
      - volatile-lru
    ports:
      - "127.0.0.1:6379:6379"
    volumes:
      - /data/redis:/data
```

验证：

```bash
redis-cli -h 127.0.0.1 -p 6379 -a '<PASSWORD>' ping
```

**完成标志**：返回 `PONG`。

> 对话记忆 TTL 7 天、术语缓存 12 小时，所有键都应带 TTL；`volatile-lru` 不会误删无 TTL 的键。

### 4.5 MinIO

#### 方式 A：使用现有 MinIO

申请：

| 项 | 要求 |
|---|---|
| Endpoint | `http://<MINIO_HOST>:9000` 或 HTTPS |
| 桶 | `knowledge`、`agent-export` |
| 账号 | 仅 `knowledge` 读、`agent-export` 读写 |
| 生命周期 | `agent-export/exports/` 3 天过期 |
| 预签名 | 允许，有效期 24 小时 |

#### 方式 B：本机 Docker

```yaml
services:
  minio:
    image: minio/minio:<PINNED_RELEASE>
    container_name: yms-minio
    restart: unless-stopped
    command: server /data --console-address ":9001"
    environment:
      MINIO_ROOT_USER: ${MINIO_ROOT_USER}
      MINIO_ROOT_PASSWORD: ${MINIO_ROOT_PASSWORD}
    ports:
      - "127.0.0.1:9000:9000"
      - "127.0.0.1:9001:9001"
    volumes:
      - /data/minio:/data
```

启动后创建桶（Console 或 `mc`）：

```bash
mc alias set local http://127.0.0.1:9000 "<ROOT_USER>" "<ROOT_PASSWORD>"
mc mb --ignore-existing local/knowledge
mc mb --ignore-existing local/agent-export
mc ilm rule add --expire-days 3 local/agent-export --prefix "exports/"
mc ilm rule ls local/agent-export
```

> `mc ilm` 子命令随版本略有差异；若 `rule add` 不存在，用 Console 的 Lifecycle 配置。以“`exports/` 下对象 3 天过期”为准。

#### 预签名 URL 的访问方式（已决策 D-07 O-01）

采用**独立域名**：`https://minio.<DOMAIN>` → `127.0.0.1:9000`，证书 SAN 包含该域名；应用配置 `MINIO_PUBLIC_ENDPOINT=https://minio.<DOMAIN>`。安全组仅放通办公网/VPN。

本地或无域名环境：`MINIO_PUBLIC_ENDPOINT` 留空，回退 `http://127.0.0.1:9000`，下载走应用本地接口 `/api/agent/files/local?day=&name=`。

Nginx 需增加独立 server 块（见 4.9）并复用同一证书；若证书不包含 `minio.<DOMAIN>`，重新签发或增加 SAN。该方式要求 MinIO 对象读取权限仅通过预签名 URL 授予，不开放匿名访问。

**完成标志**：两个桶存在；应用账号可读 `knowledge`、读写 `agent-export`；生命周期规则可见。

### 4.6 部署模型资产

```bash
sudo mkdir -p /opt/yms-agent/assets/models
sudo tar -xzf bge-small-zh-v1.5.tar.gz -C /opt/yms-agent/assets/models
sudo chown -R yms:yms /opt/yms-agent/assets/models
```

校验：

```bash
sha256sum /opt/yms-agent/assets/models/bge-small-zh-v1.5.tar.gz
```

离线环境变量（写入应用 env）：

```text
HF_HUB_OFFLINE=1
TRANSFORMERS_OFFLINE=1
```

**完成标志**：`/opt/yms-agent/assets/models/bge-small-zh-v1.5` 下有 `config.json`、`model.safetensors`、`tokenizer.json` 等文件；断网可加载并输出 512 维。

### 4.7 应用配置

配置文件：`/etc/yms-agent/agent.env`

```bash
sudo mkdir -p /etc/yms-agent
sudo chown root:yms /etc/yms-agent
sudo chmod 750 /etc/yms-agent
sudo touch /etc/yms-agent/agent.env
sudo chown root:yms /etc/yms-agent/agent.env
sudo chmod 640 /etc/yms-agent/agent.env
```

模板见第 5 节。注意：

1. **systemd 的 `EnvironmentFile` 不做 `${VAR}` 展开**，必须写字面值。
2. 密码中含 `#`、空格等字符时，用引号包住整个值；连接串中的密码要做 URL 编码。
3. `APP_WORKERS=1` 不可改；单实例 + 进程内状态是 SRS 的硬约束。

**完成标志**：`sudo -u yms cat /etc/yms-agent/agent.env` 可读；权限为 `640`。

### 4.8 systemd 托管

`/etc/systemd/system/yms-agent.service`：

```ini
[Unit]
Description=YMS Agent (Python)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=yms
Group=yms
WorkingDirectory=/opt/yms-agent/app
EnvironmentFile=/etc/yms-agent/agent.env
ExecStart=/opt/yms-agent/.venv/bin/uvicorn app.main:app \
  --host 127.0.0.1 --port 18080 --workers 1 \
  --proxy-headers --forwarded-allow-ips=127.0.0.1
Restart=on-failure
RestartSec=5
TimeoutStopSec=30
KillSignal=SIGTERM
LimitNOFILE=65535
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

启用：

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now yms-agent
sudo systemctl status yms-agent --no-pager
sudo journalctl -u yms-agent -n 100 --no-pager
```

**完成标志**：`active (running)`；`curl http://127.0.0.1:18080/actuator/health` 返回 200。

### 4.9 Nginx 与 TLS

1. 安装：

```bash
sudo apt install -y nginx
```

2. 放置证书：

```bash
sudo mkdir -p /etc/nginx/certs
sudo cp <CERT> /etc/nginx/certs/yms-agent.crt
sudo cp <KEY>  /etc/nginx/certs/yms-agent.key
sudo chmod 600 /etc/nginx/certs/yms-agent.key
```

3. 复制配置：

```bash
sudo cp /opt/yms-agent/deploy/nginx-yms-agent.conf /etc/nginx/conf.d/yms-agent.conf
```

以 `../external-actions/nginx-yms-agent.conf` 为基线，至少确认：

| 项 | 要求 |
|---|---|
| `server_name` | `<DOMAIN>` |
| 证书路径 | `/etc/nginx/certs/yms-agent.crt|.key` |
| 办公网/VPN | `allow 192.168.0.0/24; allow 192.168.2.0/24; deny all;` |
| 管理端点 | 仅 `10.11.1.0/24` |
| SSE | `proxy_buffering off; proxy_cache off; proxy_read_timeout 600s; proxy_set_header Connection '';` |
| 响应头 | `add_header X-Accel-Buffering no always;` |
| 上传 | `client_max_body_size 8m;` |
| MinIO 域名 | 增加 `minio.<DOMAIN>` server 块，反代 `127.0.0.1:9000`；仅放通办公网/VPN |

MinIO 独立域名 Nginx 片段（与主站同一证书，证书 SAN 必须包含 `minio.<DOMAIN>`）：

```nginx
server {
    listen 443 ssl http2;
    server_name minio.<DOMAIN>;

    ssl_certificate     /etc/nginx/certs/yms-agent.crt;
    ssl_certificate_key /etc/nginx/certs/yms-agent.key;
    ssl_protocols TLSv1.2 TLSv1.3;

    client_max_body_size 100m;
    server_tokens off;

    allow 192.168.0.0/24;
    allow 192.168.2.0/24;
    deny all;

    location / {
        proxy_pass http://127.0.0.1:9000;
        proxy_http_version 1.1;
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;
    }
}
```

> 预签名 URL 的 `Host` 必须与 `MINIO_PUBLIC_ENDPOINT` 一致，否则 MinIO 验签失败（403）。

> 若实际网段不同，以运维确认值为准；不要在未确认时放开 `0.0.0.0/0`。

4. 校验并重载：

```bash
sudo nginx -t
sudo systemctl reload nginx
```

5. 验证：

```bash
curl -k -s https://<DOMAIN>/actuator/health
curl -k -N -X POST https://<DOMAIN>/api/agent/chat/stream \
  -H 'Content-Type: application/json' \
  -H 'Accept: text/event-stream' \
  -d '{"message":"ping"}'
```

**完成标志**：健康检查 200；SSE 逐步输出，不是一次性返回。

### 4.10 防火墙与安全组

按 `../external-actions/security-group-rules.csv` 落地，核心规则：

| 方向 | 端口 | 源 | 动作 |
|---|---|---|---|
| 入站 | 443 | 办公网、VPN | allow |
| 入站 | 443 | 其他 | deny |
| 入站 | 18080 | 任意 | deny |
| 入站 | 22 | 管理员网段 | allow |
| 入站 | 5432/6379/9000/9001 | 仅应用/管理员网段 | allow |
| 出站 | 443 | `api.deepseek.com` | allow |

主机侧验证：

```bash
ss -lntp | grep -E '18080|5432|6379|9000|9001'
```

期望：18080/5432/6379/9000 绑定 `127.0.0.1`；只有 Nginx 绑定 `0.0.0.0:443`。

从未授权机器验证：

```bash
curl --connect-timeout 3 -k https://<DOMAIN>/actuator/health
```

期望：连接失败或 403。

**完成标志**：端口绑定正确；未授权来源不可达。

### 4.11 日志、备份与巡检

#### 日志

```bash
sudo journalctl -u yms-agent --since "1 hour ago"
sudo journalctl -u yms-agent -f
sudo tail -f /var/log/nginx/access.log
```

要求：

- 应用日志包含 `traceId`；单请求耗时 >1000ms 打 WARN（SRS FR-OPS-002）。
- 日志不得打印 `Authorization`、DeepSeek Key、数据库密码、MinIO Secret。
- 保留至少 30 天；按磁盘容量调整。

#### 备份

PostgreSQL（每日 02:00）：

```bash
sudo -u postgres pg_dump -Fc ymswell_pg > /data/backup/ymswell_pg-$(date +%F).dump
```

使用 `~/.pgpass` 或 `PGPASSWORD`，不要把密码写在命令行。

MinIO：

```bash
mc mirror --overwrite local/knowledge /data/backup/minio/knowledge
```

保留策略建议：

| 对象 | 频率 | 保留 |
|---|---|---|
| PostgreSQL | 每日 | 30 天 |
| MinIO `knowledge` | 每周 | 8 周 |
| 配置文件/Prompt/术语 | 每次变更 | 版本库 |
| 模型资产 | 一次 | 永久 |

#### 巡检

| 项 | 命令 | 阈值 |
|---|---|---|
| 磁盘 | `df -h` | 使用率 <80% |
| 内存 | `free -h` | 可用 >2 GB |
| 应用 | `systemctl is-active yms-agent` | active |
| 健康 | `curl -s 127.0.0.1:18080/actuator/health` | 200 |
| PG 连接 | `psql ... -c 'select 1'` | 1 |
| Redis | `redis-cli ping` | PONG |
| MinIO | `mc ls local/knowledge` | 正常 |

---

## 5. 配置清单

### 5.1 应用配置模板

写入 `/etc/yms-agent/agent.env`（生产）或 `D:\Work3-py\glorysoft\yms-agent\.env`（本地）：

```dotenv
# ===== 运行 =====
APP_ENV=prod
APP_HOST=127.0.0.1
APP_PORT=18080
APP_WORKERS=1
APP_LOG_LEVEL=INFO
TZ=Asia/Shanghai

# ===== 路径 =====
APP_PROMPT_DIR=/opt/yms-agent/assets/prompts
APP_API_CATALOG_DIR=/opt/yms-agent/apis
APP_TERM_DIR=/opt/yms-agent/terms
APP_DASHBOARD_TEMPLATE_DIR=/opt/yms-agent/templates/dashboard
APP_EXPORT_FALLBACK_DIR=/data/exports
APP_MODEL_PATH=/opt/yms-agent/assets/models/bge-small-zh-v1.5

# ===== DeepSeek =====
DEEPSEEK_BASE_URL=https://api.deepseek.com/v1
DEEPSEEK_API_KEY=<SET_ME>
DEEPSEEK_MODEL=deepseek-chat
DEEPSEEK_TEMPERATURE=0
DEEPSEEK_MAX_TOKENS=1024
DEEPSEEK_TIMEOUT_SECONDS=60
DEEPSEEK_MAX_RETRIES=2

# ===== 下游 YMS =====
YMS_BASE_URL=http://127.0.0.1:8080
YMS_CONNECT_TIMEOUT_SECONDS=3
YMS_READ_TIMEOUT_SECONDS=10
YMS_MAX_CONNECTIONS=200
YMS_MAX_KEEPALIVE=100
YMS_BULKHEAD_MAX_CONCURRENT=120
YMS_RETRY_MAX_ATTEMPTS=2
YMS_CIRCUIT_FAILURE_RATE=50
YMS_CIRCUIT_OPEN_SECONDS=10

# ===== PostgreSQL =====
POSTGRES_DSN=postgresql://yms_agent:<SET_ME>@127.0.0.1:5432/ymswell_pg
POSTGRES_POOL_MIN=2
POSTGRES_POOL_MAX=10

# ===== Redis =====
REDIS_URL=redis://:<SET_ME>@127.0.0.1:6379/0
REDIS_CHAT_MEMORY_TTL_SECONDS=604800
REDIS_TERM_CACHE_TTL_SECONDS=43200

# ===== MinIO =====
MINIO_ENDPOINT=http://127.0.0.1:9000
MINIO_PUBLIC_ENDPOINT=https://minio.<DOMAIN>
MINIO_ACCESS_KEY=<SET_ME>
MINIO_SECRET_KEY=<SET_ME>
MINIO_BUCKET_KNOWLEDGE=knowledge
MINIO_BUCKET_EXPORT=agent-export
MINIO_SECURE=false
MINIO_REGION=us-east-1
MINIO_PRESIGN_EXPIRES_SECONDS=86400

# ===== 模型 =====
EMBEDDING_DEVICE=cpu
EMBEDDING_BATCH_SIZE=64
EMBEDDING_DIM=512
HF_HUB_OFFLINE=1
TRANSFORMERS_OFFLINE=1
OCR_ENABLED=false

# ===== RAG =====
RAG_SYNC_ON_STARTUP=true
RAG_CLEAR_ON_EMPTY_SOURCE=false
RAG_MAX_OBJECTS=10000

# ===== 数据集 =====
DATASET_SPOOL_THRESHOLD=200000

# ===== 代理（按需）=====
# HTTPS_PROXY=http://<PROXY_HOST>:<PORT>
# NO_PROXY=127.0.0.1,localhost,<YMS_HOST>,<PG_HOST>,<REDIS_HOST>,<MINIO_HOST>
```

### 5.2 变量说明

| 变量 | 必填 | 说明 |
|---|---|---|
| `APP_ENV` | 是 | `dev`/`test`/`prod`；影响调试页/日志级别 |
| `APP_WORKERS` | 是 | 固定 `1`；多 worker 会破坏进程内状态 |
| `APP_EXPORT_FALLBACK_DIR` | 是 | MinIO 失败时的本地兜底目录 |
| `APP_MODEL_PATH` | 是 | bge-small-zh-v1.5 本地目录 |
| `DEEPSEEK_API_KEY` | 是 | 密钥，权限 600/640 |
| `YMS_BASE_URL` | 是 | 开发 `http://127.0.0.1:8080`；测试/生产填真实地址 |
| `POSTGRES_DSN` | 是 | 密码含特殊字符时 URL 编码 |
| `REDIS_URL` | 是 | 格式 `redis://:<password>@host:6379/0` |
| `MINIO_PUBLIC_ENDPOINT` | 生产是 | 预签名 URL 的对外地址，生产 `https://minio.<DOMAIN>`；本地可留空回退 `MINIO_ENDPOINT`/本地下载 |
| `DATASET_SPOOL_THRESHOLD` | 否 | 数据集落临时 NDJSON 的阈值，默认 `200000` |
| `EMBEDDING_DIM` | 是 | 固定 512，与 pgvector 列一致 |
| `HF_HUB_OFFLINE` | 生产是 | 禁止运行时访问 Hugging Face |
| `OCR_ENABLED` | 否 | Phase 1 默认 `false`；开启需装 Tesseract |
| `RAG_SYNC_ON_STARTUP` | 否 | 启动后台重建索引，默认 `true` |
| `RAG_CLEAR_ON_EMPTY_SOURCE` | 否 | 知识源为空是否清空索引，默认 `false` |

### 5.3 不放进环境变量的配置

以下属于业务调参，按 SRS 3.9 固化为代码/配置文件默认值，不通过环境变量逐台改：

- RAG 分块 500/80、表格 180–320/0、图片 120–260/0、召回 50/50、RRF k=60、重排 12/0.70/0.25、top6/4200。
- API 路由召回 5/5、融合权重 0.30/0.55/0.15、高置信 0.72/0.08。
- 决策门控 0.78/0.68/0.62/0.58、LLM 0.60。
- 看板意图 0.55、命令 0.45、24 列、22 类、待补全 15 分钟、状态 6 小时。
- 数据集 1000/页 × 500 页、幂等 2 小时。
- 术语学习 2 条/消息、术语表 12 条/1200 字符。

---

## 6. 启动顺序与总验收

### 6.1 启动顺序

```text
1. PostgreSQL（先确认 pgvector）
2. Redis
3. MinIO（确认桶）
4. 模型文件（本地路径可加载）
5. Python 应用（127.0.0.1:18080）
6. Nginx（443）
```

依赖未就绪时启动应用会健康检查失败；按顺序排查，不要先怀疑代码。

### 6.2 冒烟命令

```bash
# 1) 依赖
docker compose -f /opt/yms-agent/deploy/docker-compose.yml ps
redis-cli -a '<PASSWORD>' ping
mc ls local/knowledge

# 2) 模型
/opt/yms-agent/.venv/bin/python - <<'PY'
from sentence_transformers import SentenceTransformer
m = SentenceTransformer("/opt/yms-agent/assets/models/bge-small-zh-v1.5", device="cpu")
print(m.encode(["良率"], normalize_embeddings=True).shape)
PY

# 3) 应用
curl -s http://127.0.0.1:18080/actuator/health
curl -s http://127.0.0.1:18080/apis/stats
curl -s http://127.0.0.1:18080/rag/stats
curl -s http://127.0.0.1:18080/terms/stats

# 4) 对话（SSE）
curl -N -X POST http://127.0.0.1:18080/api/agent/chat/stream \
  -H 'Content-Type: application/json' \
  -H 'Accept: text/event-stream' \
  -d '{"message":"ping"}'

# 5) 入口
curl -k -s https://<DOMAIN>/actuator/health
```

### 6.3 验收清单

| # | 类别 | 检查项 | 通过标准 | 结果 |
|---|---|---|---|---|
| 1 | 系统 | Python 版本 | 3.11+，推荐 3.12 | ☐ |
| 2 | 系统 | 时间同步 | `System clock synchronized: yes` | ☐ |
| 3 | 依赖 | PostgreSQL | 可连，UTF8，时区正确 | ☐ |
| 4 | 依赖 | pgvector | `vector`、`pg_trgm` 扩展有版本，`vector(512)` 可用 | ☐ |
| 5 | 依赖 | Redis | `PONG`，密码生效，仅内网 | ☐ |
| 6 | 依赖 | MinIO | 两桶存在，应用账号权限正确 | ☐ |
| 7 | 依赖 | 导出生命周期 | `exports/` 3 天过期 | ☐ |
| 7a | 依赖 | MinIO 域名 | `https://minio.<DOMAIN>` 可访问；预签名 URL 可下载 | ☐ |
| 8 | 模型 | 本地加载 | 断网可加载 | ☐ |
| 9 | 模型 | 维度 | 输出 `(1, 512)` | ☐ |
| 10 | 外部 | DeepSeek | chat 返回 `choices` | ☐ |
| 11 | 外部 | YMS mock | 12 接口可调 | ☐ |
| 12 | 应用 | 健康 | `/actuator/health` 200 | ☐ |
| 13 | 应用 | API 目录 | `apiCount=12` | ☐ |
| 14 | 应用 | RAG 统计 | 200，segments 可读 | ☐ |
| 15 | 应用 | 术语统计 | 200，计数可读 | ☐ |
| 16 | 应用 | SSE | 有 `session`/`delta`/`done` | ☐ |
| 17 | 安全 | 端口绑定 | 18080/5432/6379/9000 仅 `127.0.0.1` | ☐ |
| 18 | 安全 | 入口限制 | 未授权来源 443 不可达 | ☐ |
| 19 | 安全 | 管理端点 | 非管理员网段 403 | ☐ |
| 20 | 运维 | 开机自启 | 重启后服务自动恢复 | ☐ |
| 21 | 运维 | 优雅停机 | 停止时在途请求尽量完成，≤30s | ☐ |
| 22 | 运维 | 备份 | PG 备份文件可生成、可恢复验证 | ☐ |

### 6.4 验证记录模板

```text
环境：dev / test / prod
主机：____________________
执行人：__________________
日期：____________________
代码版本：________________
配置版本：________________

| # | 结果（通过/失败） | 证据（命令输出/截图路径） | 备注 |
|---|------------------|--------------------------|------|
| 1 |                  |                          |      |
| … |                  |                          |      |

失败项与处理：
________________________________________________________________
________________________________________________________________
```

---

## 7. 常见问题

| 现象 | 很可能的原因 | 处理 |
|---|---|---|
| `docker compose` 不存在 | Docker Desktop 未启动 / Compose v2 未装 | 启动 Desktop；`docker compose version` |
| `python` 无输出/弹商店 | Windows Store 占位程序 | 先 `conda activate yms_agent`；用 `where python` 检查 |
| `CREATE EXTENSION vector` 失败 | 用了普通 `postgres` 镜像 | 换 `pgvector/pgvector:pg16` |
| `psycopg` 安装报 `pg_config` | 无编译环境 | 用 `psycopg[binary]` 轮子，或装 `libpq-dev` |
| `torch` 下载几个 GB | Linux PyPI 默认带 CUDA | 用 CPU 索引 `https://download.pytorch.org/whl/cpu` |
| 模型下载 401/超时 | 外网/HF 不可达 | 用 ModelScope 或离线包 |
| DeepSeek 401 | Key 错误 | 重新生成，检查是否有多余空格 |
| DeepSeek 402 | 余额不足 | 充值或换 Key |
| DeepSeek 超时 | 出站被拦 | 放通 `api.deepseek.com:443` 或配代理 |
| SSE 一次性返回 | Nginx 缓冲 | `proxy_buffering off`、`X-Accel-Buffering no` |
| Nginx 502 | 应用未监听/崩溃 | `systemctl status`、`journalctl`、`ss -lntp` |
| 预签名 URL 403 | Host/路径不匹配、时钟偏差 | 用 `MINIO_PUBLIC_ENDPOINT`；校时；确认证书 SAN |
| Redis 连接 `NOAUTH` | URL 未带密码 | `redis://:<password>@...` |
| 中文日志乱码 | Windows 终端编码 | `chcp.com 65001`；统一 UTF-8 |
| systemd 配置不生效 | `${VAR}` 不展开 | env 文件写字面值 |
| 重启后会话丢失 | 多 worker / 进程内状态 | `APP_WORKERS=1`；单实例 |
| 磁盘被导出文件占满 | 本地兜底未清理 | 配 `exports/` 清理；MinIO 生命周期 3 天 |

---

## 8. 交付物清单

环境搭建完成后，服务器上应有：

| 路径 | 内容 |
|---|---|
| `/opt/yms-agent/app` | Python 应用代码 |
| `/opt/yms-agent/.venv` | 虚拟环境 |
| `/opt/yms-agent/assets/models/bge-small-zh-v1.5` | 模型 |
| `/opt/yms-agent/assets/prompts` | 9 个 Prompt |
| `/opt/yms-agent/apis` | 12 个 API 目录 JSON |
| `/opt/yms-agent/terms` | 术语/规则初始数据 |
| `/opt/yms-agent/templates/dashboard` | 23 个模板 / 22 类图表 |
| `/opt/yms-agent/deploy/docker-compose.yml` | 依赖编排（自建时） |
| `/opt/yms-agent/deploy/nginx-yms-agent.conf` | Nginx 基线 |
| `/etc/systemd/system/yms-agent.service` | 服务单元 |
| `/etc/yms-agent/agent.env` | 环境配置（含密钥，640） |
| `/data/exports` | 导出本地兜底 |
| `/data/backup` | 备份 |

文档侧：

```text
2155/dev/
├─ README.md
├─ 01-environment-setup.md      ← 本文件
├─ 02-technical-design.md       ← 下一步
└─ iterations/
```

---

## 9. 下一步

环境验收通过后进入 **技术方案设计**，产出 `02-technical-design.md`，至少覆盖：

1. Python 工程结构与模块边界（对应 SRS 9 个模块）。
2. 配置模型与启动/关闭生命周期。
3. 数据模型与迁移（RAG、术语、规则、幂等）。
4. SSE 流式实现与错误处理。
5. 三条确定性短路 + 通用链路的编排。
6. RAG 索引/召回/重排流水线。
7. 数据集工作流状态机。
8. 看板模板与 JSON 生成。
9. 下游客户端韧性策略。
10. 测试策略与每轮人工验证方式。

> 环境搭建遇到与本手册不一致的现场条件，先记录“实际值 + 差异原因”，不要默默改配置；技术方案会统一收口。

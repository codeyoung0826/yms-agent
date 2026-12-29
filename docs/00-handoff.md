# yms-agent（Python 版）· 开发交接

> 日期：2026-12-23
> 用途：把旧会话（`D:\Work1-idea\glorysoft\agent`）的上下文交接给本仓库的新开发会话
> 权威来源：`D:\Work1-idea\glorysoft\agent\2155\{prd,dev}`。本仓库 `docs/` 为只读快照；若冲突，以源目录为准。

## 1. 项目背景

- 原项目：Java 版 YMS Agent（半导体 STDF 数据分析与良率管理企业 AI Agent），位于 `D:\Work1-idea\glorysoft\agent`，基线 `2155/dev` / `1bb79af`。
- 当前项目：Python 重构版，项目名 `yms-agent`，根目录 `D:\Work3-py\glorysoft\yms-agent`。
- 最终需求基线：`FINAL-SRS-YMS-Agent-v1.0.md`（81 FR / 104 BR）。
- 技术方案：`02-technical-design.md` v1.1（2026-12-23 评审定稿，6 项待定已决策 D-07）。
- 当前阶段：需求、环境手册、技术方案已完成；**代码尚未开始**；下一步为 **IN-01 工程骨架与契约层**。
- 本地开发环境约定（2026-12-23）：Conda 沙箱 `yms_agent`（Python 3.12）+ PyCharm，详见 2.5。

## 2. 本仓库已复制的上下文

| 文件 | 说明 |
|---|---|
| `CLAUDE.md` | 新会话自动读取的项目约定 |
| `docs/requirements/FINAL-SRS-YMS-Agent-v1.0.md` | 最终需求基线（只读快照） |
| `docs/01-environment-setup.md` | 环境搭建手册（只读快照） |
| `docs/02-technical-design.md` | 技术方案 v1.1（只读快照） |
| `docs/03-decision-record-2026-12-23.md` | 评审结论与 O-01~O-06 决策 |
| `test-env/` | 12 个下游 mock + PostgreSQL/Redis/MinIO 编排（从 `2155/test-env` 复制） |
| `docs/iterations/` | 后续每轮人工验证清单存放处（空） |

未复制到本仓库、仍在源目录的内容：

- `2155/prd/` 全量 PRD 包（背景、附录、证据）——需要时读源目录。
- `2155/external-actions/` 外部动作模板与 Nginx/安全组文件。
- Java 源码（只读参考，不复制）。
- 旧会话 transcript：`C:\Users\Glory\.claude\projects\D--Work1-idea-glorysoft-agent\3e6735a1-72a1-4070-babe-884692f9e3a0.jsonl`（约 9 MB，不建议整份加载）。

## 2.5 本地 Python 沙箱与 PyCharm（Conda，2026-12-23 约定）

### 2.5.1 固定约定

| 项 | 值 |
|---|---|
| 沙箱名称 | `yms_agent` |
| Python | 3.12 |
| 环境目录 | `C:\Users\Glory\anaconda3\envs\yms_agent` |
| 解释器 | `C:\Users\Glory\anaconda3\envs\yms_agent\python.exe` |
| 项目根目录 | `D:\Work3-py\glorysoft\yms-agent` |
| 依赖安装 | 激活沙箱后使用 `pip`；不使用 `.venv` / `uv venv` |
| IDE | PyCharm，解释器指向上述 `python.exe` |

> 当前机器已安装 Anaconda（`C:\Users\Glory\anaconda3`，conda 25.11.1），还没有 `yms_agent` 环境。若实际安装在别处，以 `conda info --base` 为准。

### 2.5.2 创建沙箱

**PowerShell / CMD / Anaconda Prompt**：

```bat
conda create -n yms_agent python=3.12 -y
conda activate yms_agent
python --version
where python
```

**Git Bash**（conda 默认不一定进 PATH）：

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

说明：

- 若 `conda create` 在默认 channel 很慢或失败，改用 `conda create -n yms_agent -c conda-forge python=3.12 -y`。
- 不要在项目里再执行 `python -m venv .venv` 或 `uv venv`；一个项目只保留 `yms_agent` 一个沙箱，避免解释器混用。
- 如果 Git Bash 每次都要 `source`，可执行 `conda init bash` 后重开终端；不执行也行，每次先 `source` 即可。

验证：

```bash
conda env list
conda run -n yms_agent python --version
```

期望：列表中出现 `yms_agent`，版本为 3.12.x。

### 2.5.3 PyCharm 绑定解释器

当前 `.idea` 里配置的是 `Python 3.13`，必须改成 `yms_agent`。

1. PyCharm 打开 `D:\Work3-py\glorysoft\yms-agent`。
2. `File > Settings > Project: yms-agent > Python Interpreter`。
3. 右上角 `Add Interpreter > Add Local Interpreter`。
4. 选择 `Conda Environment > Existing environment`。
5. 解释器路径选择：

```text
C:\Users\Glory\anaconda3\envs\yms_agent\python.exe
```

6. 勾选该解释器，点击 `OK / Apply`。
7. 确认项目右下角解释器显示 `yms_agent` 或上述路径，而不是 `Python 3.13`。

验证：

- PyCharm 内置终端执行 `python --version`，应为 3.12.x。
- 执行 `where python`（Windows 终端）或 `which python`（Git Bash），应指向 `anaconda3\envs\yms_agent\python.exe`。
- 如果终端没有自动激活，先执行 `conda activate yms_agent`；Git Bash 先执行 2.5.2 的 `source`。

> 不要在 PyCharm 里选择 `Python 3.13`、系统 Python 或 `test-env/.venv` 作为项目解释器。

### 2.5.4 安装项目依赖（IN-01 产出依赖清单后）

在激活的 `yms_agent` 环境中执行：

```bash
cd /d/Work3-py/glorysoft/yms-agent
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

如果 IN-01 使用 `pyproject.toml` 而不是 `requirements.txt`，改用：

```bash
python -m pip install -e .
```

常用验证：

```bash
python -c "import fastapi, uvicorn, pydantic, httpx; print('ok')"
```

如需本地 CPU 版 PyTorch（bge 模型用）：

```bash
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
```

说明：

- 依赖安装完成后，可在 PyCharm 的 `Python Packages` 工具窗口看到包。
- `uv` 可作为备选，但不要在仓库创建 `.venv`；若使用 `uv pip install`，必须加 `--python "$(which python)"` 或确保它指向当前 conda 环境。
- 依赖清单由 IN-01 产出；本阶段先完成沙箱与解释器绑定，不急着装大量包。

### 2.5.5 启动本地依赖与 mock 下游

依赖容器（Docker Desktop，可选但推荐）：

```bash
cd /d/Work3-py/glorysoft/yms-agent/test-env
docker compose up -d
docker compose ps
```

mock 下游（可直接复用 `yms_agent` 沙箱，无需另建 `.venv`）：

```bash
cd /d/Work3-py/glorysoft/yms-agent/test-env
conda activate yms_agent
python -m pip install -r requirements.txt
python -m uvicorn mock_downstream:app --host 127.0.0.1 --port 8080
```

验证：

```bash
curl -s http://127.0.0.1:8080/health
```

> 若使用 PowerShell，`curl` 可能是别名；改用 `curl.exe` 或 Git Bash。

### 2.5.6 启动应用（IN-01 完成后）

**命令行**：

```bash
cd /d/Work3-py/glorysoft/yms-agent
conda activate yms_agent
python -m uvicorn app.main:app --host 127.0.0.1 --port 18080 --reload --workers 1
```

**PyCharm Run Configuration**：

| 项 | 值 |
|---|---|
| Name | `yms-agent dev` |
| Script | `uvicorn`（或 `python -m uvicorn`） |
| Parameters | `app.main:app --host 127.0.0.1 --port 18080 --reload --workers 1` |
| Working directory | `D:\Work3-py\glorysoft\yms-agent` |
| Python interpreter | `yms_agent`（`...\envs\yms_agent\python.exe`） |

验证：

```bash
curl -s http://127.0.0.1:18080/actuator/health
```

> `--workers 1` 必须保留；`--reload` 只用于本地。

### 2.5.7 本地环境验收清单

- [ ] `conda env list` 能看到 `yms_agent`
- [ ] `conda run -n yms_agent python --version` 为 3.12.x
- [ ] PyCharm 项目解释器指向 `...\envs\yms_agent\python.exe`
- [ ] PyCharm 终端 `python --version` 为 3.12.x
- [ ] 仓库内没有 `.venv` 目录
- [ ] `python -m pip --version` 属于 `yms_agent`
- [ ] Docker 依赖容器已启动（可选，IN-03+ 需要）
- [ ] mock 下游 `/health` 可访问（可选）

### 2.5.8 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `conda` 命令不存在 | PATH 未包含 Anaconda | 用 Anaconda Prompt；Git Bash 先 `source /c/Users/Glory/anaconda3/etc/profile.d/conda.sh` |
| `conda create` 很慢/超时 | 默认源慢 | 加 `-c conda-forge`；或配置镜像 |
| PyCharm 仍显示 Python 3.13 | 解释器未切换 | 按 2.5.3 重新绑定；确认 `.idea/misc.xml` 的 `project-jdk-name` 变为 `yms_agent` 或对应路径 |
| `python` 弹 Microsoft Store | 用了系统占位程序 | 确认已 `conda activate yms_agent`；用 `where python` 检查 |
| pip 安装慢 | 默认 PyPI | 临时加 `-i https://pypi.tuna.tsinghua.edu.cn/simple` 或公司镜像 |
| 仓库出现 `.venv` | 误用 `uv venv`/`venv` | 删除 `.venv`，统一用 `yms_agent` |
| mock 启动报端口占用 | 8080 被占 | 换端口启动并同步 `.env` 的 `YMS_BASE_URL` |

## 3. 新开发会话怎么开

1. 在 PyCharm 打开 `D:\Work3-py\glorysoft\yms-agent`。
2. 按 2.5.3 确认项目解释器是 `yms_agent`。
3. 在 PyCharm 内置终端执行（确保已激活沙箱）：

```bash
cd /d/Work3-py/glorysoft/yms-agent
conda activate yms_agent
claude
```

Git Bash 若 `conda activate` 不可用，先执行：

```bash
source /c/Users/Glory/anaconda3/etc/profile.d/conda.sh
conda activate yms_agent
```

或使用 Claude Code 的“打开项目/选择目录”选择该目录。
4. 新会话会自动读取：
   - 本仓库 `CLAUDE.md`
   - `docs/` 下的文档（按需）
   - 已复制到 `C:\Users\Glory\.claude\projects\D--Work3-py-glorysoft-yms-agent\memory\` 的项目记忆
5. 开场直接说：

```text
这是 yms-agent Python 重构项目的新开发会话。
请先读 CLAUDE.md、docs/02-technical-design.md 和 docs/requirements/FINAL-SRS-YMS-Agent-v1.0.md，
然后按技术方案第 16 节开始 IN-01（工程骨架与契约层）。
完成代码后，在 docs/iterations/ 产出 IN-01-verify.md 人工验证清单。
```

## 4. 是否需要新会话

**建议新开。** 原因：

- 旧会话工作目录是 Java 项目，文件检索、路径、Git 状态都指向旧仓库；继续在旧会话写 Python 代码容易混淆两个项目。
- 旧会话上下文已很长，继续叠加代码实现会不断压缩，细节容易丢。
- 新会话以 `yms-agent` 为根目录，路径干净，文档和代码都在同一个工程内。

## 5. 旧会话是否还要保留

保留，用于：

- 修改需求文档、技术方案、决策记录、网络方案（这些在 `2155` 下）。
- 追溯 Java 行为、证据行号、PRD 反向生成细节。

新会话用于：

- Python 代码、测试、依赖、运行验证、迭代清单。

如果后续要改 SRS/技术方案，建议回旧会话改源文档，再同步快照到本仓库 `docs/`；避免两个副本漂移。

## 6. 新会话开场检查清单

- [ ] 当前目录是 `D:\Work3-py\glorysoft\yms-agent`
- [ ] `CLAUDE.md` 已存在并被读取
- [ ] PyCharm 项目解释器是 `yms_agent`（`C:\Users\Glory\anaconda3\envs\yms_agent\python.exe`）
- [ ] PyCharm 终端 `python --version` 为 3.12.x
- [ ] 仓库内没有 `.venv` 目录
- [ ] 已确认 `docs/02-technical-design.md` 是 v1.1
- [ ] 已确认 `docs/requirements/FINAL-SRS-YMS-Agent-v1.0.md` 可读
- [ ] 代码从 IN-01 开始，不直接跳 IN-03+
- [ ] 每轮结束生成 `docs/iterations/IN-xx-verify.md`

## 7. 不要在本次交接中做的事

- 不要把旧会话 transcript 整份贴进新会话（噪音大、易超上下文）。
- 不要在新仓库重复生成 PRD 或技术方案；只引用。
- 不要把 Java 源码复制进 Python 仓库。
- 不要在代码里硬编码域名/IP/CIDR/密钥。

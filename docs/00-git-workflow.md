# Git 版本管理操作步骤（本地 + GitHub 远程）

> 项目：`yms-agent`（`D:\Work3-py\glorysoft\yms-agent`）
> 远程仓库：`https://github.com/codeyoung0826/yms-agent.git`（默认分支 `main`）
> 日期：2026-12-27
> 适用阶段：IN-01 已完成，代码尚未纳入版本管理 → 首次提交并推送
> 执行环境：**Git Bash**

---

## 0. 当前状态（已完成，无需重复）

| 项 | 状态 |
|---|---|
| 本地仓库 | 已执行 `git init -b main`（分支 `main`） |
| `.gitignore` | 已补充截图、IDE、缓存、本地配置、密钥类文件规则 |
| 待提交文件 | 78 个（源码、测试、脚本、文档、`test-env/`、`.env.example`） |
| 未提交任何 commit | 本地 `HEAD` 尚未产生；remote 还没有 `main` 分支 |

`.gitignore` 中与本次相关的规则：

```gitignore
# 环境与密钥
.env
.env.*
!.env.example
*.pem
*.key

# Python 缓存与测试产物
__pycache__/
*.py[cod]
*.egg-info/
build/
dist/
.pytest_cache/
.coverage
coverage.xml
htmlcov/
.ruff_cache/

# 运行时产物
var/
*.log

# 模型与二进制资产（按环境下载）
assets/models/*
!assets/models/.gitkeep

# 本地验证截图（本次生成，不推送）
/1.png
/2.webp
/3.png
.screenshot-images/

# IDE 与本地个人配置
.idea/
.vscode/
.claude/
```

> 说明：`test-env/.env.example` 也随仓库提交（只有占位值），`test-env/.gitignore` 已忽略其 `.env` 与 `.venv/`。
> `assets/prompts/`、`apis/`、`terms/`、`templates/dashboard/` 目前仅含 `.gitkeep` 占位，待后继迭代放入资产。

---

## 1. 第一次提交前：确认身份与网络

**执行环境：Git Bash**

```bash
cd /d/Work3-py/glorysoft/yms-agent

# 查看当前生效的作者（本仓库）
git config user.name
git config user.email
```

> ⚠️ 注意：本机 `~/.gitconfig` 里的 `user.email = xiuquan.yang@glorysoft.comm`（结尾是 `.comm`，拼写疑似有误）。
> 如果不改，提交会带上这个错误邮箱，GitHub 也无法关联到你的账号。
> **建议在仓库内设置一次（只影响本仓库）：**

```bash
git config user.name  "杨秀全"
git config user.email "你的GitHub已验证邮箱"   # 例如在 GitHub 账号里绑定的邮箱
```

**网络：本机直连 github.com 不通（curl 超时），需要通过本机代理。** 当前 Windows 系统代理是 `127.0.0.1:7897`（已确认通过它访问 GitHub 返回 200）。

- 方式 A（只给本仓库设置，推荐）：

```bash
git config http.proxy http://127.0.0.1:7897
git config https.proxy http://127.0.0.1:7897
```

- 方式 B（全局设置）：把 `--local` 省略，或执行 `git config --global http.proxy http://127.0.0.1:7897`。
- 方式 C（不改配置，单次临时生效）：在命令前加 `git -c http.proxy=http://127.0.0.1:7897 ...`。
- 如果以后代理端口变了（常见 7890/7897），同步改这里即可。

验证能连上远程（应无输出且退出码 0；空仓库没有 ref）：

```bash
git ls-remote https://github.com/codeyoung0826/yms-agent.git; echo "exit=$?"
```

---

## 2. 检查将要提交的文件（安全闸）

**执行环境：Git Bash**

```bash
# 查看待提交文件清单（应只有源码/测试/文档/配置样例）
git status --short

# 逐项确认被忽略的文件（应全部显示 IGNORED）
for f in .env .coverage .pytest_cache .ruff_cache .idea _artifacts/var/server.log \
         1.png 2.webp 3.png .screenshot-images/screenshot-1798123151772.png; do
  printf '%-50s -> ' "$f"; git check-ignore -q "$f" && echo IGNORED || echo "!! 未被忽略"
done
```

预期：
- `git status --short` 只有 `??` 列出的待加文件，数量 78 个左右；
- `.env`（若以后创建）、缓存、`.idea`、`_artifacts/`（含日志、截图、覆盖率）、三张截图、`.screenshot-images/` 全部 IGNORED；
- 待提交清单中**不得出现** `.env`、`*.pem`、`*.key`、`*.log`、截图。

> ⚠️ **仓库当前是公开（public）**（用 GitHub API 查到 `"private": false`）。提交前请确认：
> - `docs/01-environment-setup.md`、`docs/02-technical-design.md`、`docs/03-decision-record-2026-12-23.md`、`test-env/.env.example`、`test-env/README.md` 中含内网 IP/网段（`10.11.1.15`、`10.11.1.0/24`、`192.168.0.0/24`、`192.168.2.0/24`）和内部域名 `yms-agent.internal`。
> - 公开仓库会把这些信息暴露给所有人。**建议先将 GitHub 仓库切换为 Private**（GitHub → 仓库 → Settings → General → Danger Zone → Change repository visibility → Make private），或在首次推送前先处理。
> - 如果确实要公开，建议先脱敏文档里的真实内网地址（换成 `<YMS_HOST>` 等占位符）再推送。

---

## 3. 首次提交（本地）

**执行环境：Git Bash**

```bash
cd /d/Work3-py/glorysoft/yms-agent

# 1) 暂存
git add -A

# 2) 再核对一次已暂存的清单（防止误加）
git diff --cached --stat | tail -5
git diff --cached --name-only | grep -iE "\.env$|\.pem$|\.key$|\.log$|\.png$|\.webp$" && echo "!! 发现有不应提交的文件，先 git reset" || echo "OK: 无敏感/临时文件"

# 3) 提交
git commit -m "chore: IN-01 工程骨架与契约层（骨架、配置、Trace、统一错误、SSE 编码、健康检查、16 端点占位）"

# 4) 查看提交
git log --oneline -3
git show --stat --oneline HEAD | head -10
```

### 提交信息规范（团队约定，后续沿用）

采用 Conventional Commits，简洁、可读、可检索：

| 前缀 | 含义 | 示例 |
|---|---|---|
| `feat:` | 新功能 | `feat(chat): IN-02 对话主链路` |
| `fix:` | 修 bug | `fix(sse): error 后不再发送 done` |
| `chore:` | 工程/构建/依赖 | `chore: IN-01 工程骨架与契约层` |
| `docs:` | 文档 | `docs: IN-02 人工验证清单` |
| `test:` | 测试 | `test: 补充路由契约测试` |
| `refactor:` | 重构 | `refactor(routing): 拆分参数合并` |

建议格式：`<type>(<scope>): <中文说明>`，scope 可省略；一个提交只做一件事。迭代提交建议带上迭代号（如 `IN-02`），方便按迭代追溯。

---

## 4. 首次推送并建立上游

**执行环境：Git Bash**

```bash
cd /d/Work3-py/glorysoft/yms-agent

# 1) 关联远程
git remote add origin https://github.com/codeyoung0826/yms-agent.git
git remote -v

# 2) 首次推送并绑定上游 main（后续可直接 git push）
git push -u origin main
```

如果 GitHub 要求凭据，Windows 上会弹出 Credential Manager（Git for Windows 自带）：
- 用 GitHub 账号登录/Personal Access Token（PAT，需勾选 `repo` 权限）；
- 本机没有 SSH key（`~/.ssh` 不存在），先用 HTTPS 即可，不要在聊天里发 token；
- 推送成功后再执行 `git branch -vv`，应看到 `main ... [origin/main]`。

首次推送常见结果与处理：

| 现象 | 原因 | 处理 |
|---|---|---|
| `Failed to connect to github.com:443` / 超时 | 未走代理 | 确认已设 `git config http.proxy http://127.0.0.1:7897`，且代理程序在运行 |
| `fatal: refusing to merge unrelated histories` / 非快进 | 远端已有提交（例如初始化 README） | 先 `git pull --rebase origin main` 解决后再 `git push` |
| `remote: Support for password authentication was removed` | GitHub 不支持账号密码 | 使用 PAT 或 SSH key，或通过 Git Credential Manager 登录 |
| `403` / 无权限 | 当前登录 GitHub 账号不是 `codeyoung0826` 或没有写权限 | 核实凭据账号或仓库权限 |
| `! [remote rejected] ... protected branch` | 远端 `main` 受保护 | 推送到新分支再开 PR，或调整保护规则 |

推送成功后核对（Git Bash）：

```bash
git log --oneline -3
git branch -vv
git ls-remote origin
```

浏览器打开 `https://github.com/codeyoung0826/yms-agent` 应能看到文件与提交。

---

## 5. 后续日常流程（IN-02 起）

**执行环境：Git Bash**

开始新一轮迭代前先同步：

```bash
cd /d/Work3-py/glorysoft/yms-agent
git checkout main
git pull --ff-only
```

建议按小步提交，每轮迭代至少一次提交 + 推送：

```bash
# 看改了什么
git status
git diff

# 分步暂存（可选）
git add app/chat app/llm tests/
git add docs/iterations/IN-02-verify.md

# 提交
git commit -m "feat(chat): IN-02 对话主链路与 /chat/detail"

# 推送
git push
```

分支建议（多人协作或较大改动时）：

```bash
git checkout -b feat/in-02-chat
# ... 提交 ...
git push -u origin feat/in-02-chat
# 在 GitHub 开 Pull Request，评审后合并到 main
```

回退/撤销速查：

| 场景 | 命令 |
|---|---|
| 撤销工作区未暂存改动 | `git restore <file>` |
| 撤销暂存（取消 `git add`） | `git restore --staged <file>` |
| 修改最近一次提交信息 | `git commit --amend -m "新信息"`（未推送时用） |
| 误提交进暂存区但还没 commit | `git reset` 或 `git restore --staged .` |
| 查看某次提交内容 | `git show <commit-id>` |

提交前检查清单（每轮执行）：

```bash
git status                                       # 只应有预期文件
git diff --cached --name-only | grep -iE "\.env$|\.pem$|\.key$|\.log$|\.png$|\.webp$" && echo "!! 检查敏感/临时文件" || echo "OK"
python -m pytest -q                              # 测试通过再提交
```

> 备份建议：`git push` 后可在 GitHub 仓库页确认；如使用 PyCharm，可在 `Settings > Version Control > Git` 中确认 Git 路径为 Git Bash 自带 git，并可直接通过 UI 提交/推送（本质与上面命令行一致）。

---

## 6. 本项目不应提交的文件速查

| 类型 | 示例 | `.gitignore` 规则 |
|---|---|---|
| 环境变量/密钥 | `.env`、`.env.*`、`*.pem`、`*.key`（保留 `.env.example`） | `.env`、`.env.*`、`!.env.example`、`*.pem`、`*.key` |
| Python 缓存 | `__pycache__/`、`*.pyc` | `__pycache__/`、`*.py[cod]` |
| 测试/检查产物 | `.pytest_cache/`、`.ruff_cache/`、`.coverage`、`htmlcov/` | 对应规则 |
| 运行时产物 | `_artifacts/`、`_artifacts/var/server.log`、`*.log` | `_artifacts/`、`*.log` |
| 模型/大文件 | `assets/models/bge-small-zh-v1.5/` | `assets/models/*` + 保留 `.gitkeep` |
| 本地截图 | `1.png`、`2.webp`、`3.png`、`.screenshot-images/` | 对应规则 |
| IDE/个人配置 | `.idea/`、`.vscode/`、`.claude/` | 对应规则 |

> 如果以后要新增需要忽略的文件类型，编辑仓库根 `.gitignore` 并提交；已经误提交的文件需 `git rm --cached <file>` 后再提交。

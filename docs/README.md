# docs 文档地图

> 本目录为 `yms-agent` 的需求、设计、环境与迭代验证文档快照。
> 源目录：`D:\Work1-idea\glorysoft\agent\2155\{prd,dev}`；如源目录更新，先改源目录再同步本目录快照。

## 主脉络与分支脉络

**主脉络**是 **SRS（需求）→ 技术方案（设计）→ 迭代验证（`iterations/`）** 的价值交付链；
**分支脉络**是 **交接（`00-handoff`）、环境（`01-environment-setup`）、决策（`03-decision-record`）、git 工程规范（`00-git-workflow`）** 四条支撑线。

## 文档索引

| 文件 | 一句话职责 |
|---|---|
| `docs/requirements/FINAL-SRS-YMS-Agent-v1.0.md` | 最终需求基线：81 FR / 104 BR，对外行为、字段、阈值与验收标准（主脉络·需求） |
| `docs/02-technical-design.md` | 技术方案 v1.1：技术选型、模块划分、契约实现、关键流程与迭代计划（主脉络·设计） |
| `docs/iterations/IN-01-verify.md` | IN-01 人工验证清单：前置条件、用例表、证据与失败回传模板（主脉络·验证） |
| `docs/iterations/IN-02-verify.md` | IN-02 人工验证清单：DeepSeek 客户端、工具循环、Redis 记忆、流式/同步对话与契约资产 |
| `docs/00-handoff.md` | 上下文交接：项目背景、仓库已复制内容、本地 Conda/PyCharm 环境约定与开新会话步骤 |
| `docs/01-environment-setup.md` | 环境搭建手册：依赖安装、PG/Redis/MinIO、下游 mock、配置清单与故障排查 |
| `docs/03-decision-record-2026-12-23.md` | 评审结论与 O-01~O-06（D-07）决策记录：MinIO 对外地址、PPT 模板、中文词法、数据集 spool、域名/证书/CIDR、SSE 严格程度 |
| `docs/00-git-workflow.md` | Git 版本管理操作步骤：首次提交/推送、代理与身份、日常流程与不应提交文件清单 |
| `docs/README.md` | 本文件：docs 文档地图、冲突优先级与推荐阅读顺序 |

## 冲突优先级

```text
FINAL-SRS（行为/字段/阈值/验收）
  > 02-technical-design（技术选型/模块/实现方式）
  > Java 代码（仅用于歧义对照，不作为需求）
```

## 推荐阅读顺序

1. **交接** — `docs/00-handoff.md`
2. **SRS** — `docs/requirements/FINAL-SRS-YMS-Agent-v1.0.md`
3. **技术方案** — `docs/02-technical-design.md`
4. **环境** — `docs/01-environment-setup.md`
5. **决策** — `docs/03-decision-record-2026-12-23.md`
6. **迭代验证** — `docs/iterations/`（当前：`IN-02-verify.md`）
7. **Git 工作流** — `docs/00-git-workflow.md`

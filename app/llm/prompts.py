"""Prompt 资产管理（SRS 3.8 / 技术方案 18.2）。

- 启动时从 ``APP_PROMPT_DIR`` 加载 9 个契约 Prompt；缺失即启动失败。
- Prompt 作为只读文本缓存，不拼接、不改写；具体拼装在调用方完成。
"""

from __future__ import annotations

from pathlib import Path

REQUIRED_PROMPT_FILES: tuple[str, ...] = (
    "agent-system.txt",
    "api-routing-rerank-system.txt",
    "chat-route-inference-system.txt",
    "dashboard-dataset-reference-inference-system.txt",
    "dashboard-intent-inference-system.txt",
    "follow-up-intent-inference-system.txt",
    "parameter-extraction-system.txt",
    "rag-rerank-system.txt",
    "time-range-inference-system.txt",
)

AGENT_SYSTEM_PROMPT = "agent-system"


class PromptAssetError(RuntimeError):
    """Prompt 契约资产缺失或不可读；启动应失败。"""


class PromptLibrary:
    """按名称读取的 Prompt 集合。"""

    def __init__(self, prompts: dict[str, str]) -> None:
        self._prompts = prompts

    def get(self, name: str) -> str:
        try:
            return self._prompts[name]
        except KeyError:
            raise PromptAssetError(f"未定义的 Prompt：{name!r}") from None

    @property
    def agent_system(self) -> str:
        return self._prompts[AGENT_SYSTEM_PROMPT]

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._prompts))


def load_prompts(prompt_dir: Path) -> PromptLibrary:
    """加载并校验 9 个契约 Prompt；任一缺失抛 ``PromptAssetError``。"""
    missing = [name for name in REQUIRED_PROMPT_FILES if not (prompt_dir / name).is_file()]
    if missing:
        raise PromptAssetError(f"Prompt 契约资产缺失（目录 {prompt_dir}）：{', '.join(missing)}")
    prompts: dict[str, str] = {}
    for filename in REQUIRED_PROMPT_FILES:
        path = prompt_dir / filename
        try:
            content = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise PromptAssetError(f"Prompt 读取失败：{filename}（{type(exc).__name__}）") from None
        if not content.strip():
            raise PromptAssetError(f"Prompt 内容为空：{filename}")
        # 文件名去掉 -system.txt 后缀作为逻辑名称，例如 agent-system.txt -> agent-system
        prompts[filename.removesuffix(".txt")] = content
    return PromptLibrary(prompts)

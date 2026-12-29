"""工具注册表与 IN-02 内置工具（技术方案 6.1 / 6.2）。

IN-02 仅打通 ``listAvailableApis``；``callHttpApi`` 等工具在 IN-03 接入。
- 工具结果统一为文本/JSON 字符串；失败返回 ``{status:"ERROR",message:...}``，不抛异常给模型。
- 模型可见的工具定义使用 OpenAI function calling JSON Schema。
- ``workflowOnly`` API 不进入模型可见目录，dispatcher 再做硬拦截（IN-03 完整接入）。
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.routing.api_catalog import ApiCatalog

_logger = logging.getLogger("yms_agent.tools")

# 工具结果预览/SSE 截断上限（SRS BR-QUERY-008 / 3.3）
TOOL_RESULT_PREVIEW_CHARS = 2_000
SSE_TOOL_RESULT_MAX_CHARS = 500

# 仅用于内部路由决策、不进入 done.toolResults 的工具（对照 Java NON_REUSABLE_TOOL_NAMES）
INTERNAL_TOOL_NAMES: frozenset[str] = frozenset({"listAvailableApis", "searchRelevantApis"})


@dataclass(slots=True)
class ToolSpec:
    """模型可见工具定义。"""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(slots=True)
class ToolResult:
    """一次工具执行的结果。"""

    name: str
    arguments: str
    result: str
    failed: bool
    duration_ms: float = 0.0


ToolHandler = Callable[[dict[str, Any]], Awaitable[str]]


class ToolRegistry:
    """工具注册表：名称 -> (定义, 异步处理器)。"""

    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec] = {}
        self._handlers: dict[str, ToolHandler] = {}

    def register(self, spec: ToolSpec, handler: ToolHandler) -> None:
        if spec.name in self._specs:
            raise ValueError(f"工具重复注册：{spec.name}")
        self._specs[spec.name] = spec
        self._handlers[spec.name] = handler

    def specs(self) -> list[ToolSpec]:
        return list(self._specs.values())

    def openai_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": spec.parameters,
                },
            }
            for spec in self._specs.values()
        ]

    def has(self, name: str) -> bool:
        return name in self._handlers

    async def execute(self, name: str, arguments: str) -> ToolResult:
        """执行工具：任何异常都转成可读错误，不向调用方抛出。"""
        started = time.perf_counter()
        if name not in self._handlers:
            result = _error_payload(f"未知工具：{name}")
            _log_tool(name, started, failed=True)
            return ToolResult(name=name, arguments=arguments, result=result, failed=True)
        try:
            parsed = _parse_arguments(arguments)
        except ValueError as exc:
            result = _error_payload(str(exc))
            _log_tool(name, started, failed=True)
            return ToolResult(name=name, arguments=arguments, result=result, failed=True)
        try:
            result = await self._handlers[name](parsed)
            failed = _is_error_result(result)
        except Exception:  # noqa: BLE001 - 工具失败不得破坏对话消息序列
            _logger.exception("工具执行异常：%s", name, extra={"event": "tool_failed", "tool": name})
            result = _error_payload("工具执行异常")
            failed = True
        _log_tool(name, started, failed=failed)
        return ToolResult(
            name=name,
            arguments=arguments,
            result=result,
            failed=failed,
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
        )


def _parse_arguments(arguments: str) -> dict[str, Any]:
    if not arguments or not arguments.strip():
        return {}
    try:
        parsed = json.loads(arguments)
    except json.JSONDecodeError:
        raise ValueError("工具参数不是合法 JSON") from None
    if parsed is None:
        return {}
    if not isinstance(parsed, dict):
        raise ValueError("工具参数必须是 JSON 对象")
    return parsed


def _error_payload(message: str) -> str:
    return json.dumps(
        {"responseType": "TEXT", "status": "ERROR", "message": message},
        ensure_ascii=False,
    )


def _is_error_result(result: str) -> bool:
    try:
        parsed = json.loads(result)
    except (TypeError, json.JSONDecodeError):
        return False
    return isinstance(parsed, dict) and str(parsed.get("status", "")).upper() == "ERROR"


def _log_tool(name: str, started: float, *, failed: bool) -> None:
    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    _logger.info(
        "tool executed name=%s elapsedMs=%s failed=%s",
        name,
        duration_ms,
        failed,
        extra={"event": "tool_executed", "tool": name, "durationMs": duration_ms},
    )


def truncate_preview(text: str, limit: int = SSE_TOOL_RESULT_MAX_CHARS) -> str:
    """SSE ``tool_done.result`` 截断到 500 字符（SRS 3.3）。"""
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def build_default_registry(catalog: ApiCatalog) -> ToolRegistry:
    """IN-02 工具集：仅 ``listAvailableApis``；其余工具由 IN-03 追加。"""
    registry = ToolRegistry()

    async def list_available_apis(_args: dict[str, Any]) -> str:
        text = catalog.catalog_as_text()
        if not text:
            return json.dumps({"responseType": "TEXT", "status": "OK", "apis": []}, ensure_ascii=False)
        return text

    registry.register(
        ToolSpec(
            name="listAvailableApis",
            description=(
                "返回所有可调用的下游 HTTP API 定义（名称、方法、路径、描述与参数）。"
                "当接口选择不明确时，优先调用该工具。该工具输出仅用于内部路由决策，不得直接向用户复述。"
            ),
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
        ),
        list_available_apis,
    )
    return registry


def truncate_model_visible(result: str, limit: int = 12_000) -> str:
    """模型上下文中的工具结果裁剪（SRS BR-QUERY-007 的简化版；IN-03 接入完整压缩）。"""
    if len(result) <= limit:
        return result
    return result[:limit] + "\n...[已截断]"

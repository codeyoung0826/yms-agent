"""API 目录加载（SRS 3.6 / 技术方案 5.3）。

- 支持 ``apis/*.json``：对象、数组、``{"apis": [...]}`` 三种文件格式。
- ``name`` 唯一；重复时后者忽略并记录 WARN。
- 禁用（enabled=false）的 API 不进入模型可见目录。
- 热加载/统计端点在 IN-03 接入；本模块提供启动加载与目录文本。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.schemas.api import ApiDefinition

_logger = logging.getLogger("yms_agent.api_catalog")


class ApiCatalogError(RuntimeError):
    """API 目录缺失或格式非法；启动应失败。"""


def _read_definitions(path: Path) -> list[ApiDefinition]:
    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ApiCatalogError(f"API 目录读取失败：{path.name}（{type(exc).__name__}）") from None
    except json.JSONDecodeError as exc:
        raise ApiCatalogError(f"API 目录不是合法 JSON：{path.name}（第 {exc.lineno} 行）") from None

    if isinstance(raw, list):
        nodes = raw
    elif isinstance(raw, dict) and isinstance(raw.get("apis"), list):
        nodes = raw["apis"]
    elif isinstance(raw, dict):
        nodes = [raw]
    else:
        raise ApiCatalogError(f"API 目录格式不支持：{path.name}")

    definitions: list[ApiDefinition] = []
    for index, node in enumerate(nodes):
        if not isinstance(node, dict):
            raise ApiCatalogError(f"API 定义不是对象：{path.name}#[{index}]")
        try:
            definitions.append(ApiDefinition.model_validate(node))
        except ValidationError as exc:
            first = exc.errors()[0]
            loc = ".".join(str(part) for part in first.get("loc", ())) or "api"
            raise ApiCatalogError(f"API 定义非法：{path.name}#[{index}] {loc}: {first.get('msg', '')}") from None
    return definitions


class ApiCatalog:
    """已加载的 API 定义集合（按名称小写索引）。"""

    def __init__(self, definitions: list[ApiDefinition]) -> None:
        self._definitions: dict[str, ApiDefinition] = {}
        for definition in definitions:
            if not definition.name.strip():
                raise ApiCatalogError("API name 不能为空")
            if not definition.path.strip():
                raise ApiCatalogError(f"API path 不能为空：{definition.name}")
            key = definition.name.strip().lower()
            if key in self._definitions:
                _logger.warning("发现重复 API 名称，已忽略：%s", definition.name)
                continue
            self._definitions[key] = definition

    def __len__(self) -> int:
        return len(self._definitions)

    def find(self, name: str) -> ApiDefinition | None:
        if not name or not name.strip():
            return None
        return self._definitions.get(name.strip().lower())

    def list_visible(self) -> list[ApiDefinition]:
        """模型可见 API：仅 enabled，按名称排序（与技术方案 5.3 / Java 版一致）。"""
        return sorted(
            (definition for definition in self._definitions.values() if definition.enabled),
            key=lambda item: item.name.lower(),
        )

    def catalog_as_text(self) -> str:
        """生成给模型使用的目录文本，包含名称、描述与参数定义。"""
        lines: list[str] = []
        for api in self.list_visible():
            lines.append(f"- name: {api.name}")
            lines.append(f"  method: {api.method}")
            lines.append(f"  path: {api.path}")
            lines.append(f"  description: {api.description}")
            lines.append(f"  operationType: {api.operation_type}")
            lines.append(f"  workflowOnly: {str(api.workflow_only).lower()}")
            if api.workflow_name:
                lines.append(f"  workflowName: {api.workflow_name}")
            if api.params:
                lines.append("  params:")
                for param in api.params:
                    fixed = f", fixedValue={param.fixed_value!r}" if param.fixed_value is not None else ""
                    default = f", defaultValue={param.default_value!r}" if param.default_value is not None else ""
                    lines.append(
                        f"    - {param.name} ({param.in_}, {param.type}, "
                        f"required={str(param.required).lower()}) {param.description}{fixed}{default}"
                    )
        return "\n".join(lines)


def load_api_catalog(catalog_dir: Path) -> ApiCatalog:
    """加载目录下全部 ``*.json``；目录缺失或无任何定义时抛 ``ApiCatalogError``。"""
    if not catalog_dir.is_dir():
        raise ApiCatalogError(f"API 目录不存在：{catalog_dir}")
    files = sorted(catalog_dir.glob("*.json"))
    if not files:
        raise ApiCatalogError(f"API 目录为空（未找到 *.json）：{catalog_dir}")
    definitions: list[ApiDefinition] = []
    for path in files:
        definitions.extend(_read_definitions(path))
    if not definitions:
        raise ApiCatalogError(f"API 目录未定义任何接口：{catalog_dir}")
    return ApiCatalog(definitions)

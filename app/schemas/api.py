"""API 目录 DTO（SRS 3.6 / 技术方案 5.3）。

JSON 字段为 Java 版 `default-apis.json` 的 camelCase 命名；内部使用 snake_case 属性，
通过 ``Field(alias=...)`` 兼容读取。
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ApiParam(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    name: str
    in_: Literal["PATH", "QUERY", "BODY"] = Field(default="QUERY", alias="in")
    type: str = "STRING"
    required: bool = False
    description: str = ""
    fixed_value: Any | None = Field(default=None, alias="fixedValue")
    default_value: Any | None = Field(default=None, alias="defaultValue")
    option_mappings: dict[str, Any] | None = Field(default=None, alias="optionMappings")


class ApiDefinition(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    name: str
    description: str = ""
    method: Literal["GET", "POST", "PUT", "DELETE"] = "GET"
    path: str
    params: list[ApiParam] = Field(default_factory=list)
    operation_type: Literal["READ", "WRITE"] = Field(default="READ", alias="operationType")
    workflow_only: bool = Field(default=False, alias="workflowOnly")
    workflow_name: str | None = Field(default=None, alias="workflowName")
    response_type: Literal["JSON", "FILE"] = Field(default="JSON", alias="responseType")
    response_mapping: dict[str, Any] = Field(default_factory=dict, alias="responseMapping")
    param_aliases: dict[str, Any] = Field(default_factory=dict, alias="paramAliases")
    intent_keywords: list[str] = Field(default_factory=list, alias="intentKeywords")
    examples: list[str] = Field(default_factory=list)
    category: str | None = None
    tags: list[str] = Field(default_factory=list)
    version: str | None = None
    strict_params: bool = Field(default=False, alias="strictParams")
    enabled: bool = True

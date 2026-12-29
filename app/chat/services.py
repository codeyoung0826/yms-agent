"""运行时服务装配（技术方案 2.4 / 6.1 / 13.2）。

- 启动时构建：Prompt 资产、API 目录、DeepSeek 客户端、工具注册表、Redis 记忆。
- Prompt/API 目录缺失属契约资产缺失，直接抛错使启动失败。
- Redis 不可用仅 WARN 并降级，不阻塞对话（技术方案 14.3）。
- 测试可通过 ``create_app(services=...)`` 注入替身，不访问外部依赖。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from app.chat.memory import ChatMemory
from app.chat.orchestration import OrchestrationDeps
from app.core.config import Settings
from app.llm.client import DeepSeekClient
from app.llm.prompts import PromptLibrary, load_prompts
from app.observability.health import health_service
from app.routing.api_catalog import ApiCatalog, load_api_catalog
from app.storage.redis import RedisStore, build_redis_store
from app.tools.registry import ToolRegistry, build_default_registry

_logger = logging.getLogger("yms_agent.services")


@dataclass(slots=True)
class AppServices:
    settings: Settings
    prompts: PromptLibrary
    api_catalog: ApiCatalog
    llm: DeepSeekClient
    tools: ToolRegistry
    redis: RedisStore
    memory: ChatMemory

    def orchestration_deps(self) -> OrchestrationDeps:
        return OrchestrationDeps(
            llm=self.llm,  # type: ignore[arg-type] - 测试可注入结构兼容的替身
            tools=self.tools,
            prompts=self.prompts,
            memory=self.memory,
        )

    def register_health_checks(self) -> None:
        """注册 IN-02 已接入的组件检查器：redis（真实 PING）。

        ``db``/``minio``/``rag`` 待后续迭代接入；``llm`` 健康检查不消耗 token，
        保持 UNKNOWN，由对话请求本身的错误映射兜底。
        """
        health_service.reset()
        health_service.register("redis", self._check_redis)

    async def _check_redis(self) -> bool:
        return await self.redis.ping()

    async def close(self) -> None:
        await self.llm.close()
        await self.redis.close()


def build_services(settings: Settings) -> AppServices:
    """按配置构建运行时服务；契约资产缺失时抛 ``PromptAssetError`` / ``ApiCatalogError``。"""
    prompts = load_prompts(settings.app_prompt_dir)
    api_catalog = load_api_catalog(settings.app_api_catalog_dir)
    llm = DeepSeekClient(settings)
    tools = build_default_registry(api_catalog)
    redis = build_redis_store(settings)
    memory = ChatMemory(redis)
    _logger.info(
        "runtime services ready prompts=%s apis=%s tools=%s",
        len(prompts.names()),
        len(api_catalog),
        len(tools.specs()),
        extra={"event": "services_ready"},
    )
    return AppServices(
        settings=settings,
        prompts=prompts,
        api_catalog=api_catalog,
        llm=llm,
        tools=tools,
        redis=redis,
        memory=memory,
    )

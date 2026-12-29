"""DeepSeek 客户端封装（技术方案 2.3 / 6.2 / 12.1）。

- 使用 OpenAI SDK 调 DeepSeek（``deepseek-chat``，temperature=0，max_tokens=1024，60s，重试 2）。
- 本模块只负责模型的流式对话与工具调用事件；不写业务分支、不落库。
- 对外异常统一为 ``LlmError`` 家族，携带可读中文消息与 ``http_status``（如 401/402/429），
  由路由层决定映射为 SSE ``error`` 或 HTTP 502/500。
- 日志只打用途、耗时、token 数，**绝不打印 Prompt 全文、回答全文、Authorization 或密钥**。
"""

from __future__ import annotations

import contextlib
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    PermissionDeniedError,
    RateLimitError,
)
from openai.types.chat import ChatCompletionMessageParam

from app.core.config import Settings

_logger = logging.getLogger("yms_agent.llm")


class LlmError(RuntimeError):
    """模型调用失败的基类；消息可直接展示给用户。"""

    def __init__(self, message: str, *, http_status: int = 500, detail: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.http_status = http_status
        self.detail = detail


class LlmTimeoutError(LlmError):
    def __init__(self) -> None:
        super().__init__("模型响应超时，请稍后重试", http_status=504, detail="timeout")


class LlmAuthError(LlmError):
    def __init__(self, status: int) -> None:
        super().__init__("模型鉴权失败，请检查 DEEPSEEK_API_KEY 配置", http_status=status, detail="auth")


class LlmRateLimitError(LlmError):
    def __init__(self) -> None:
        super().__init__("模型调用过于频繁，请稍后重试", http_status=429, detail="rate_limit")


class LlmConnectionError(LlmError):
    def __init__(self) -> None:
        super().__init__("无法连接模型服务，请检查网络或 DEEPSEEK_BASE_URL 配置", http_status=503, detail="connection")


class LlmServiceError(LlmError):
    def __init__(self, http_status: int) -> None:
        super().__init__(f"模型服务返回异常状态（{http_status}），请稍后重试", http_status=http_status, detail="status")


@dataclass(slots=True)
class ToolCallDelta:
    """流式返回中的单个工具调用增量。"""

    index: int
    call_id: str = ""
    name: str = ""
    arguments: str = ""


@dataclass(slots=True)
class StreamChunk:
    """归一化后的流式分片：文本增量、思考增量或工具调用增量。"""

    content: str = ""
    reasoning: str = ""
    tool_call_deltas: list[ToolCallDelta] = field(default_factory=list)
    finish_reason: str = ""


@dataclass(slots=True)
class LlmUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


def _require_credentials(settings: Settings) -> tuple[str, str]:
    if not settings.deepseek_api_key or not settings.deepseek_base_url:
        raise LlmError("模型客户端未配置：缺少 DEEPSEEK_API_KEY 或 DEEPSEEK_BASE_URL", http_status=500)
    return settings.deepseek_api_key.get_secret_value(), settings.deepseek_base_url


class DeepSeekClient:
    """对 OpenAI SDK 的薄封装；便于测试时注入替身。"""

    def __init__(self, settings: Settings) -> None:
        api_key, base_url = _require_credentials(settings)
        self._settings = settings
        self._client = AsyncOpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=settings.deepseek_timeout_seconds,
            max_retries=settings.deepseek_max_retries,
        )

    @property
    def model(self) -> str:
        return self._settings.deepseek_model

    async def close(self) -> None:
        with contextlib.suppress(Exception):
            await self._client.close()

    async def stream_chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[StreamChunk]:
        """流式调用模型；逐个产出 ``StreamChunk``。异常统一转 ``LlmError``。

        工具调用增量按 ``index`` 原样透传，由 ``app.llm.tool_loop`` 负责累计与执行。
        token 用量在流结束（或异常）时写 INFO 日志，不打印 Prompt/回答内容。
        """
        started = time.perf_counter()
        usage = LlmUsage()
        try:
            stream = await self._client.chat.completions.create(
                model=self.model,
                messages=messages,  # type: ignore[arg-type]
                tools=tools or None,
                tool_choice="auto" if tools else None,
                temperature=self._settings.deepseek_temperature,
                max_tokens=self._settings.deepseek_max_tokens,
                stream=True,
                stream_options={"include_usage": True},
            )
            async for raw in stream:
                if raw.usage:
                    usage = LlmUsage(
                        prompt_tokens=int(raw.usage.prompt_tokens or 0),
                        completion_tokens=int(raw.usage.completion_tokens or 0),
                        total_tokens=int(raw.usage.total_tokens or 0),
                    )
                if not raw.choices:
                    continue
                choice = raw.choices[0]
                delta = choice.delta
                if not delta:
                    continue
                tool_deltas: list[ToolCallDelta] = []
                for call in delta.tool_calls or []:
                    function = getattr(call, "function", None)
                    tool_deltas.append(
                        ToolCallDelta(
                            index=int(call.index or 0),
                            call_id=getattr(call, "id", None) or "",
                            name=getattr(function, "name", None) or "",
                            arguments=getattr(function, "arguments", None) or "",
                        )
                    )
                chunk = StreamChunk(
                    content=getattr(delta, "content", None) or "",
                    reasoning=getattr(delta, "reasoning_content", None) or "",
                    tool_call_deltas=tool_deltas,
                    finish_reason=choice.finish_reason or "",
                )
                if chunk.content or chunk.reasoning or chunk.tool_call_deltas or chunk.finish_reason:
                    yield chunk
        except APITimeoutError:
            raise LlmTimeoutError() from None
        except AuthenticationError as exc:
            _log_llm_failure(started, exc)
            raise LlmAuthError(exc.status_code or 401) from None
        except PermissionDeniedError as exc:
            _log_llm_failure(started, exc)
            raise LlmAuthError(exc.status_code or 403) from None
        except RateLimitError:
            _log_llm_failure(started, None)
            raise LlmRateLimitError() from None
        except APIConnectionError:
            _log_llm_failure(started, None)
            raise LlmConnectionError() from None
        except APIStatusError as exc:
            _log_llm_failure(started, exc)
            if exc.status_code in (401, 403):
                raise LlmAuthError(exc.status_code) from None
            raise LlmServiceError(exc.status_code or 500) from None
        except LlmError:
            raise
        except Exception as exc:  # noqa: BLE001 - 未预期错误统一包装，避免细节外泄
            _log_llm_failure(started, exc)
            raise LlmServiceError(500) from None
        finally:
            _log_llm_usage(started, usage)


def _log_llm_failure(started: float, exc: Exception | None) -> None:
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    _logger.warning(
        "llm call failed elapsedMs=%s reason=%s",
        elapsed_ms,
        type(exc).__name__ if exc is not None else "unknown",
        extra={"event": "llm_call_failed", "durationMs": elapsed_ms},
    )


def _log_llm_usage(started: float, usage: LlmUsage) -> None:
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    _logger.info(
        "llm call completed elapsedMs=%s promptTokens=%s completionTokens=%s totalTokens=%s",
        elapsed_ms,
        usage.prompt_tokens,
        usage.completion_tokens,
        usage.total_tokens,
        extra={"event": "llm_call_completed", "durationMs": elapsed_ms},
    )


def build_messages(system_prompt: str, user_message: str) -> list[ChatCompletionMessageParam]:
    """构造基础消息序列（system + user）；后续轮由工具循环追加。"""
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]

"""The only module that talks to the course LLM gateway.

Every gateway failure becomes one of four exception classes with a `code` and a `safe_message`.
The upstream error text is never shown to users.
"""

import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, cast

import openai
from openai import OpenAI
from openai.types.chat import ChatCompletionMessageParam

from app.config import get_settings


class LLMError(Exception):
    code = "llm_error"
    safe_message = "The AI service is unavailable. Please try again later."


class LLMTimeoutError(LLMError):
    code = "llm_timeout"
    safe_message = "The AI service took too long to respond. Please try again."


class LLMAuthError(LLMError):
    code = "llm_auth"
    safe_message = "The AI service rejected the server credentials. Please contact the administrator."


class LLMRateLimitError(LLMError):
    code = "llm_rate_limited"
    safe_message = "Too many requests to the AI service. Please wait a moment and try again."


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


@dataclass(frozen=True)
class ToolCall:
    """One function call the model asks for (Session 8). `arguments` is the raw JSON text, validated by the registry."""

    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class ChatResult:
    reply: str
    usage: Usage
    model: str
    latency_ms: int
    cost_usd: float = 0.0  # estimated from hypothetical rates in settings (Session 5)
    tool_calls: list[ToolCall] = field(default_factory=list)  # only when tools were offered (Session 8)


@dataclass(frozen=True)
class LLMResult:
    """What llm.chat() returns (Session 8): the text, or the tool calls the model wants first, and the usage."""

    text: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = Usage(0, 0, 0)


def estimate_cost(usage: Usage) -> float:
    """cost = input tokens x input rate + output tokens x output rate (rates per million tokens, from settings)."""
    settings = get_settings()
    cost = (usage.prompt_tokens * settings.price_input_per_mtok
            + usage.completion_tokens * settings.price_output_per_mtok) / 1_000_000
    return round(cost, 6)


@dataclass(frozen=True)
class StreamChunk:
    """One piece of a streamed reply. Text chunks come first; usage and finish_reason arrive near the end."""

    text: str = ""
    usage: Usage | None = None
    finish_reason: str | None = None


def _translate(exc: openai.OpenAIError) -> LLMError:
    """Map an OpenAI SDK exception to our own class. The SDK message is deliberately dropped."""
    if isinstance(exc, openai.APITimeoutError):
        return LLMTimeoutError()
    if isinstance(exc, (openai.AuthenticationError, openai.PermissionDeniedError)):
        return LLMAuthError()
    if isinstance(exc, openai.RateLimitError):
        return LLMRateLimitError()
    return LLMError()


class LLMService:
    def __init__(self, client: OpenAI, model: str) -> None:
        self.client = client
        self.model = model

    def chat(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResult:
        start = time.perf_counter()
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,  # type: ignore[arg-type]
                temperature=temperature,
                max_tokens=openai.omit if max_tokens is None else max_tokens,
                tools=tools if tools else openai.omit,  # type: ignore[arg-type]  # never send an empty list
            )
        except openai.OpenAIError as exc:
            raise _translate(exc) from exc
        latency_ms = int((time.perf_counter() - start) * 1000)
        raw = response.usage
        usage = Usage(
            prompt_tokens=raw.prompt_tokens if raw else 0,
            completion_tokens=raw.completion_tokens if raw else 0,
            total_tokens=raw.total_tokens if raw else 0,
        )
        message = response.choices[0].message
        tool_calls = [
            ToolCall(id=call.id, name=call.function.name, arguments=call.function.arguments)
            for call in message.tool_calls or []
            if call.type == "function"
        ]
        return ChatResult(
            reply=message.content or "",
            usage=usage,
            model=response.model or self.model,
            latency_ms=latency_ms,
            cost_usd=estimate_cost(usage),
            tool_calls=tool_calls,
        )

    def stream_chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> Iterator[StreamChunk]:
        """Yield the reply as it is generated. Raises LLMError subclasses before or during iteration."""
        try:
            stream = self.client.chat.completions.create(
                model=self.model,
                messages=cast("list[ChatCompletionMessageParam]", messages),
                temperature=temperature,
                stream=True,
                stream_options={"include_usage": True},
            )
        except openai.OpenAIError as exc:
            raise _translate(exc) from exc
        try:
            for chunk in stream:
                if chunk.usage is not None:
                    yield StreamChunk(
                        usage=Usage(chunk.usage.prompt_tokens, chunk.usage.completion_tokens, chunk.usage.total_tokens)
                    )
                if chunk.choices:
                    choice = chunk.choices[0]
                    yield StreamChunk(text=choice.delta.content or "", finish_reason=choice.finish_reason)
        except openai.OpenAIError as exc:
            raise _translate(exc) from exc
        finally:
            stream.close()  # stops the upstream generation if our client disconnects


@lru_cache
def get_llm() -> LLMService:
    """FastAPI dependency. Builds one OpenAI client for settings.llm_base_url (timeout 30 s, 1 retry)."""
    settings = get_settings()
    client = OpenAI(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        timeout=30.0,
        max_retries=1,
    )
    return LLMService(client, model=settings.chat_model)


def chat(
    messages: list[dict[str, Any]],
    temperature: float = 0.2,
    max_tokens: int | None = None,
    tools: list[dict[str, Any]] | None = None,
) -> LLMResult:
    """Module-level call for code outside a request (query rewriting, the tool dispatcher): get_llm().chat(...).

    With `tools` (JSON schemas) the model may answer with tool calls instead of text: result.tool_calls.
    An empty or missing tools list is not sent at all.
    """
    result = get_llm().chat(messages, temperature=temperature, max_tokens=max_tokens, tools=tools)
    return LLMResult(text=result.reply or None, tool_calls=list(result.tool_calls), usage=result.usage)

"""The only module that talks to the course LLM gateway.

Every gateway failure becomes one of four exception classes with a `code` and a `safe_message`.
The upstream error text is never shown to users.
"""

import time
from dataclasses import dataclass
from functools import lru_cache

import openai
from openai import OpenAI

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
class ChatResult:
    reply: str
    usage: Usage
    model: str
    latency_ms: int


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

    def chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> ChatResult:
        start = time.perf_counter()
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,  # type: ignore[arg-type]
                temperature=temperature,
            )
        except openai.OpenAIError as exc:
            raise _translate(exc) from exc
        latency_ms = int((time.perf_counter() - start) * 1000)
        usage = response.usage
        return ChatResult(
            reply=response.choices[0].message.content or "",
            usage=Usage(
                prompt_tokens=usage.prompt_tokens if usage else 0,
                completion_tokens=usage.completion_tokens if usage else 0,
                total_tokens=usage.total_tokens if usage else 0,
            ),
            model=response.model or self.model,
            latency_ms=latency_ms,
        )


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

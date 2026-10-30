"""Offline backend for the classroom: the real routes, with a canned streaming model.

Run from backend/:  uv run uvicorn app.dev_fake:app --port 8000
Development backup only. It never calls the gateway and is never used in production or tests.
"""

import time
from collections.abc import Iterator

from app.main import app
from app.services.llm import ChatResult, StreamChunk, Usage, get_llm

__all__ = ["app"]

CANNED_REPLY = (
    "This is the offline practice model. It streams the same answer word by word, "
    "so you can test the chat page without the course gateway."
)
WORD_DELAY_SECONDS = 0.08


class CannedLLM:
    """Same interface as LLMService. Ignores the question and returns CANNED_REPLY."""

    def _usage(self, messages: list[dict[str, str]]) -> Usage:
        prompt = sum(len(m["content"].split()) for m in messages)
        completion = len(CANNED_REPLY.split())
        return Usage(prompt_tokens=prompt, completion_tokens=completion, total_tokens=prompt + completion)

    def chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> ChatResult:
        return ChatResult(reply=CANNED_REPLY, usage=self._usage(messages), model="dev-fake", latency_ms=0)

    def stream_chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> Iterator[StreamChunk]:
        for index, word in enumerate(CANNED_REPLY.split(" ")):
            time.sleep(WORD_DELAY_SECONDS)
            yield StreamChunk(text=word if index == 0 else f" {word}")
        yield StreamChunk(finish_reason="stop")
        yield StreamChunk(usage=self._usage(messages))


_canned = CannedLLM()
app.dependency_overrides[get_llm] = lambda: _canned

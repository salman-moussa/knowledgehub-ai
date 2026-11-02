"""Offline backend for the classroom: the real routes, with a canned streaming model.

Run from backend/:  uv run uvicorn app.dev_fake:app --port 8000
Development backup only. It never calls the gateway and is never used in production or tests.

It also answers POST /v1/embeddings like an OpenAI-compatible gateway, with hashed (not learned) vectors.
Set LLM_BASE_URL=http://localhost:8001/v1 and run a second copy on port 8001 to embed and search offline.
These vectors match the synthetic data/cache/embeddings_768.parquet; they do not match course-embed.
"""

import hashlib
import math
import re
import time
from collections.abc import Iterator
from typing import Any

from pydantic import BaseModel

from app.main import app
from app.services import llm as llm_module
from app.services.llm import ChatResult, StreamChunk, Usage, estimate_cost, get_llm

__all__ = ["app"]

CANNED_REPLY = (
    "This is the offline practice model. It streams the same answer word by word, "
    "so you can test the chat page without the course gateway."
)
WORD_DELAY_SECONDS = 0.08


class CannedLLM:
    """Same interface as LLMService. Ignores the question and returns CANNED_REPLY.

    In RAG mode (the user message holds <sources>) it quotes the start of source [1] with a [1] marker,
    so citations can be practised offline. It does not read or understand the question.
    For the query rewriter (Session 7) it puts the previous user message in front of the latest one: a naive
    stand-in that lets you see rewritten_query and "Searched for" offline, not a real rewrite.
    """

    def _reply(self, messages: list[dict[str, str]]) -> str:
        prompt = messages[-1]["content"]
        if "<question>" in prompt and "Standalone query:" in prompt:
            question = prompt.partition("<question>\n")[2].partition("\n</question>")[0].strip()
            history = prompt.partition("<history>\n")[2].partition("\n</history>")[0]
            previous = [line.removeprefix("User: ") for line in history.splitlines() if line.startswith("User: ")]
            return f"{previous[-1]} {question}" if previous else question
        sources = messages[-1]["content"].partition("<sources>\n")[2].partition("\n</sources>")[0]
        lines = sources.split("\n---\n")[0].strip().splitlines()  # source [1]: header line, then the chunk text
        if len(lines) < 2:
            return CANNED_REPLY
        return f"Offline practice answer from source [1]: {' '.join(lines[1:])[:160].strip().rstrip('.')} [1]."

    def _usage(self, messages: list[dict[str, str]], reply: str) -> Usage:
        prompt = sum(len(m["content"].split()) for m in messages)
        completion = len(reply.split())
        return Usage(prompt_tokens=prompt, completion_tokens=completion, total_tokens=prompt + completion)

    def chat(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResult:
        reply = self._reply(messages)
        usage = self._usage(messages, reply)
        return ChatResult(reply=reply, usage=usage, model="dev-fake", latency_ms=0, cost_usd=estimate_cost(usage))

    def stream_chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> Iterator[StreamChunk]:
        reply = self._reply(messages)
        for index, word in enumerate(reply.split(" ")):
            time.sleep(WORD_DELAY_SECONDS)
            yield StreamChunk(text=word if index == 0 else f" {word}")
        yield StreamChunk(finish_reason="stop")
        yield StreamChunk(usage=self._usage(messages, reply))


_canned = CannedLLM()
app.dependency_overrides[get_llm] = lambda: _canned
llm_module.get_llm = lambda: _canned  # type: ignore[assignment]  # llm.chat() and rag.stream_answer() too


# ---------------------------------------------------------------------------
# Offline embeddings: feature hashing of words and word 4-grams. Texts that share words or word parts
# ("protecting", "protection") get nearby vectors; there is no real understanding of meaning.
# ---------------------------------------------------------------------------
HASH_MODEL = "dev-fake-hash-v1"
_STOPWORDS = set(
    "a an and are as at be by can do for from has have how i if in is it its my of on or our that the their "
    "this to was we what when which who will with you your".split()
)


def _features(text: str) -> Iterator[str]:
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        if word in _STOPWORDS:
            continue
        yield word
        padded = f"<{word}>"
        for i in range(len(padded) - 3):
            yield padded[i : i + 4]


def hash_embed(text: str, dim: int = 768) -> list[float]:
    """Deterministic unit vector for text: same text, same vector, on every machine."""
    counts: dict[str, int] = {}
    for feature in _features(text):
        counts[feature] = counts.get(feature, 0) + 1
    vec = [0.0] * dim
    for feature, count in counts.items():
        digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
        bucket = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if digest[4] & 1 else -1.0
        vec[bucket] += sign * (1.0 + math.log(count))
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0:
        vec[0], norm = 1.0, 1.0  # a text with only stop words still gets a valid vector
    return [x / norm for x in vec]


class _EmbeddingsRequest(BaseModel):
    model: str
    input: list[str] | str
    dimensions: int = 768


@app.post("/v1/embeddings", include_in_schema=False)
def fake_embeddings(req: _EmbeddingsRequest) -> dict[str, object]:
    texts = [req.input] if isinstance(req.input, str) else req.input
    return {
        "object": "list",
        "model": HASH_MODEL,
        "data": [
            {"object": "embedding", "index": i, "embedding": hash_embed(t, req.dimensions)} for i, t in enumerate(texts)
        ],
        "usage": {"prompt_tokens": 0, "total_tokens": 0},
    }

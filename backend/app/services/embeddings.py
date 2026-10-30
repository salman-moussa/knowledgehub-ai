"""Embedding client: batching, retries with backoff, dimension checks."""
from __future__ import annotations

import logging
import math
import random
import time
from collections.abc import Callable, Sequence

from openai import APIConnectionError, APITimeoutError, InternalServerError, OpenAI, RateLimitError

from app.config import get_settings

logger = logging.getLogger(__name__)

RETRYABLE = (RateLimitError, APITimeoutError, APIConnectionError, InternalServerError)
DEFAULT_BATCH_SIZE = 64


class EmbeddingError(RuntimeError):
    """Embedding failed after retries, or returned unusable vectors."""


def get_client() -> OpenAI:
    # max_retries=0: our own loop retries, so behaviour is visible and testable.
    settings = get_settings()
    return OpenAI(base_url=settings.llm_base_url, api_key=settings.llm_api_key.get_secret_value(),
                  timeout=30.0, max_retries=0)


def to_pgvector(vec: Sequence[float]) -> str:
    """Provided. Text form pgvector accepts: '[0.1,0.2,...]'."""
    return "[" + ",".join(f"{x:.8g}" for x in vec) + "]"


def _retry_delay(attempt: int, exc: Exception, base: float = 1.0, cap: float = 30.0) -> float:
    """If exc is a RateLimitError with a numeric Retry-After header
    (exc.response.headers.get("retry-after")), return min(cap, that value).
    Otherwise full jitter: random.uniform(0, min(cap, base * 2 ** attempt))."""
    if isinstance(exc, RateLimitError):
        retry_after = exc.response.headers.get("retry-after")
        if retry_after is not None:
            try:
                return min(cap, float(retry_after))
            except ValueError:
                pass  # an HTTP date or garbage: fall back to backoff
    return random.uniform(0, min(cap, base * 2**attempt))


def _embed_batch(client: OpenAI, batch: list[str], max_retries: int,
                 sleep: Callable[[float], None]) -> list[list[float]]:
    """Up to max_retries + 1 attempts of
    client.embeddings.create(model=get_settings().embedding_model, input=batch,
                             dimensions=get_settings().embedding_dim).
    Return the vectors sorted by item.index. On a RETRYABLE error: if it was the
    last attempt raise EmbeddingError(...) from exc; else log a warning
    (attempt, delay, error class name; never the texts) and sleep(delay).
    Any other exception propagates immediately."""
    settings = get_settings()
    for attempt in range(max_retries + 1):
        try:
            resp = client.embeddings.create(
                model=settings.embedding_model, input=batch, dimensions=settings.embedding_dim
            )
            return [item.embedding for item in sorted(resp.data, key=lambda d: d.index)]
        except RETRYABLE as exc:
            if attempt == max_retries:
                raise EmbeddingError(
                    f"embedding failed after {max_retries + 1} attempts: {type(exc).__name__}"
                ) from exc
            delay = _retry_delay(attempt, exc)
            logger.warning(
                "embedding retry",
                extra={"attempt": attempt + 1, "delay_s": round(delay, 2), "error": type(exc).__name__},
            )
            sleep(delay)
    raise AssertionError("unreachable")


def embed_texts(texts: Sequence[str], *, batch_size: int = DEFAULT_BATCH_SIZE,
                max_retries: int = 5, client: OpenAI | None = None,
                sleep: Callable[[float], None] = time.sleep) -> list[list[float]]:
    """1. ValueError if any text is empty or whitespace.
    2. For each slice of batch_size texts call _embed_batch.
    3. EmbeddingError if the number of vectors differs from the batch size, or
       any vector length differs from get_settings().embedding_dim.
    4. Return all vectors in input order."""
    if any(not t.strip() for t in texts):
        raise ValueError("cannot embed empty text")
    dim = get_settings().embedding_dim
    client = client or get_client()
    vectors: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        batch = list(texts[start : start + batch_size])
        got = _embed_batch(client, batch, max_retries, sleep)
        if len(got) != len(batch):
            raise EmbeddingError(f"expected {len(batch)} vectors, got {len(got)}")
        for vec in got:
            if len(vec) != dim:
                raise EmbeddingError(f"expected dimension {dim}, got {len(vec)}")
        vectors.extend(got)
    return vectors


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """dot(a, b) / (|a| * |b|). ValueError on different lengths or a zero vector."""
    if len(a) != len(b):
        raise ValueError("dimension mismatch")
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        raise ValueError("zero vector")
    return dot / (norm_a * norm_b)

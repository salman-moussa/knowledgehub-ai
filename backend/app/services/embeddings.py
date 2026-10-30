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
    raise NotImplementedError  # TODO(lab-04)


def _embed_batch(client: OpenAI, batch: list[str], max_retries: int,
                 sleep: Callable[[float], None]) -> list[list[float]]:
    """Up to max_retries + 1 attempts of
    client.embeddings.create(model=get_settings().embedding_model, input=batch,
                             dimensions=get_settings().embedding_dim).
    Return the vectors sorted by item.index. On a RETRYABLE error: if it was the
    last attempt raise EmbeddingError(...) from exc; else log a warning
    (attempt, delay, error class name; never the texts) and sleep(delay).
    Any other exception propagates immediately."""
    raise NotImplementedError  # TODO(lab-04)


def embed_texts(texts: Sequence[str], *, batch_size: int = DEFAULT_BATCH_SIZE,
                max_retries: int = 5, client: OpenAI | None = None,
                sleep: Callable[[float], None] = time.sleep) -> list[list[float]]:
    """1. ValueError if any text is empty or whitespace.
    2. For each slice of batch_size texts call _embed_batch.
    3. EmbeddingError if the number of vectors differs from the batch size, or
       any vector length differs from get_settings().embedding_dim.
    4. Return all vectors in input order."""
    raise NotImplementedError  # TODO(lab-04)


def cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """dot(a, b) / (|a| * |b|). ValueError on different lengths or a zero vector."""
    raise NotImplementedError  # TODO(lab-04)

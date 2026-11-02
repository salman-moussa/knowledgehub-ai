"""Reranking of a fused shortlist with the gateway rerank alias. Advanced tier only (Session 06, Prompt F.3)."""
from __future__ import annotations

from app.schemas import SearchHit


def rerank(query: str, hits: list[SearchHit], top_k: int) -> list[SearchHit]:
    """Reorder the shortlist by a rerank model and return at most top_k hits. Not built: Prompt F.3."""
    raise NotImplementedError("Advanced tier: build rerank() with Prompt F.3, or keep \"rerank\": false")

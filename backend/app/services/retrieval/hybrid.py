"""Hybrid search: vector and keyword rankings fused with weighted Reciprocal Rank Fusion (Lab 06, pair B)."""
from __future__ import annotations

from typing import Literal
from uuid import UUID

from sqlalchemy.orm import Session

from app.schemas import RetrievalConfig, SearchHit
from app.services.retrieval import keyword, rerank, vector

RRF_K = 60
RERANK_SHORTLIST = 30  # at most this many hits go to the reranker


def rrf_scores(
    rankings: list[list[int]], weights: list[float] | None = None, k: int = RRF_K
) -> dict[int, float]:
    """rankings: lists of chunk ids, best first. Score = sum of weight / (k + rank), rank from 1.
    Raise ValueError if the number of weights differs from the number of rankings."""
    weights = weights or [1.0] * len(rankings)
    scores: dict[int, float] = {}
    for ranking, weight in zip(rankings, weights, strict=True):
        for rank, chunk_id in enumerate(ranking, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + weight / (k + rank)
    return scores


def search(
    db: Session,
    query: str,
    kb_id: UUID | None = None,
    top_k: int = 10,
    *,
    allowed_kb_ids: list[UUID] | None = None,  # TODO(lab-09): required (no default), passed to both searches
    candidate_k: int = 20,
    w_vector: float = 1.0,
    w_keyword: float = 1.0,
    keyword_match: Literal["any", "all"] = "any",
) -> list[SearchHit]:
    # TODO(lab-09): pass allowed_kb_ids to both searches
    vec = vector.search(db, query, kb_id, top_k=candidate_k)
    kw = keyword.search(db, query, kb_id, top_k=candidate_k, match=keyword_match)
    scores = rrf_scores([[h.chunk_id for h in vec], [h.chunk_id for h in kw]], weights=[w_vector, w_keyword])
    by_id = {h.chunk_id: h for h in kw} | {h.chunk_id: h for h in vec}
    vector_rank = {h.chunk_id: r for r, h in enumerate(vec, start=1)}
    keyword_rank = {h.chunk_id: r for r, h in enumerate(kw, start=1)}
    vector_score = {h.chunk_id: h.score for h in vec}
    ordered = sorted(scores, key=lambda cid: (-scores[cid], cid))[:top_k]
    return [
        by_id[cid].model_copy(update={
            "score": scores[cid],
            "vector_score": vector_score.get(cid),
            "vector_rank": vector_rank.get(cid),
            "keyword_rank": keyword_rank.get(cid),
        })
        for cid in ordered
    ]


def retrieve(
    db: Session,
    query: str,
    kb_id: UUID | None,
    top_k: int,
    config: RetrievalConfig,
    *,
    allowed_kb_ids: list[UUID] | None = None,  # TODO(lab-09): required (no default), passed to every search
) -> list[SearchHit]:
    """Provided: run the retriever named in the config. The eval runner and the tournament call this.

    The searches are called through their modules (vector.search, keyword.search), so tests and the eval
    runner can replace them. With rerank, a shortlist of up to RERANK_SHORTLIST hits goes to the reranker.
    """
    depth = max(top_k, min(config.candidate_k, RERANK_SHORTLIST)) if config.rerank else top_k
    if config.mode == "vector":
        hits = vector.search(db, query, kb_id, top_k=depth)
    elif config.mode == "keyword":
        hits = keyword.search(db, query, kb_id, top_k=depth, match=config.keyword_match)
    else:
        hits = search(db, query, kb_id, top_k=depth, candidate_k=config.candidate_k, w_vector=config.w_vector,
                      w_keyword=config.w_keyword, keyword_match=config.keyword_match)
    return rerank.rerank(query, hits, top_k) if config.rerank else hits

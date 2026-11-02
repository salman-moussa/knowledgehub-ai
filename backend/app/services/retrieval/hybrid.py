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
    # TODO(lab-06)
    raise NotImplementedError("TODO(lab-06)")


def search(
    db: Session,
    query: str,
    kb_id: UUID,
    top_k: int = 10,
    *,
    candidate_k: int = 20,
    w_vector: float = 1.0,
    w_keyword: float = 1.0,
    keyword_match: Literal["any", "all"] = "any",
) -> list[SearchHit]:
    # TODO(lab-06):
    # 1. vec = vector.search(db, query, kb_id, top_k=candidate_k)
    # 2. kw = keyword.search(db, query, kb_id, top_k=candidate_k, match=keyword_match)
    # 3. scores = rrf_scores([...ids of vec...], [...ids of kw...]], weights=[w_vector, w_keyword])
    # 4. order chunk ids by (-score, chunk_id); keep top_k
    # 5. return one SearchHit per id (model_copy) with score = RRF score, and
    #    vector_score, vector_rank, keyword_rank taken from the input lists (None if absent)
    raise NotImplementedError("TODO(lab-06)")


def retrieve(db: Session, query: str, kb_id: UUID, top_k: int, config: RetrievalConfig) -> list[SearchHit]:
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

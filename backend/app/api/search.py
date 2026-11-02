"""POST /api/search: vector, keyword or hybrid search over one knowledge base.

Built by the AI agent: vector mode in Lab 04 (prompt F2), keyword and hybrid modes in Lab 06 (prompt F.1).
"""

import logging
import time
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import KnowledgeBase, User
from app.schemas import SearchRequest, SearchResponse, SearchResultItem
from app.services.embeddings import EmbeddingError, embed_texts
from app.services.retrieval import hybrid, keyword, vector
from app.services.security import rbac
from app.services.security.auth import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter(tags=["search"])

PRODUCTS_KB = "93bc9287-997c-5950-ad3c-a0592573d6a6"  # seeded by migration 0002
SEARCH_EXAMPLES: dict[str, Any] = {
    mode: {"summary": f"{mode} mode",
           "value": {"query": "TL-55 calibration interval", "kb_id": PRODUCTS_KB, "mode": mode, "top_k": 5}}
    for mode in ("vector", "keyword", "hybrid")
}


def get_embedder() -> vector.Embedder:
    """Dependency so tests can replace the gateway with a fake embedder."""
    return embed_texts


@router.post("/search", response_model=SearchResponse)
def search(
    req: Annotated[SearchRequest, Body(openapi_examples=SEARCH_EXAMPLES)],
    db: Session = Depends(get_db),
    embed: vector.Embedder = Depends(get_embedder),
    user: User = Depends(get_current_user),
) -> SearchResponse:
    if req.filters is not None and req.mode != "vector":
        raise HTTPException(
            400, detail={"code": "filters_not_supported", "message": "Filters are only supported in vector mode."}
        )
    if db.get(KnowledgeBase, req.kb_id) is None:
        raise HTTPException(404, detail={"code": "kb_not_found", "message": "knowledge base not found"})
    allowed = rbac.allowed_kb_ids(user, db)
    rbac.require_kb_access(req.kb_id, allowed)  # a clear 403; the SQL filter below is the safety net

    start = time.perf_counter()
    try:
        if req.mode == "vector":
            hits = vector.search(db, req.query, req.kb_id, req.top_k, req.filters, allowed_kb_ids=allowed, embed=embed)
        elif req.mode == "keyword":
            hits = keyword.search(db, req.query, req.kb_id, req.top_k, allowed_kb_ids=allowed,
                                  match=req.keyword_match)
        else:
            # hybrid.search() calls vector.search() with the default embedder (it has no embed parameter)
            hits = hybrid.search(db, req.query, req.kb_id, req.top_k, allowed_kb_ids=allowed,
                                 candidate_k=req.candidate_k, w_vector=req.w_vector, w_keyword=req.w_keyword,
                                 keyword_match=req.keyword_match)
    except EmbeddingError:
        logger.warning("search_embedding_failed", extra={"kb_id": str(req.kb_id)})
        raise HTTPException(
            503, detail={"code": "embedding_unavailable", "message": "embedding service unavailable, try again"}
        ) from None
    latency_ms = int((time.perf_counter() - start) * 1000)

    logger.info(
        "search",
        extra={"query_chars": len(req.query), "kb_id": str(req.kb_id), "mode": req.mode, "top_k": req.top_k,
               "results": len(hits), "latency_ms": latency_ms},
    )
    results = [
        SearchResultItem(**hit.model_dump(exclude={"score"}), score=round(hit.score, 4), rank=rank)
        for rank, hit in enumerate(hits, start=1)
    ]
    return SearchResponse(
        query=req.query, kb_id=req.kb_id, mode=req.mode, top_k=req.top_k, latency_ms=latency_ms, results=results
    )

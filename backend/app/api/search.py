"""POST /api/search: semantic search over one knowledge base (built by the AI agent in Lab 04, prompt F2)."""

import logging
import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import KnowledgeBase
from app.schemas import SearchRequest, SearchResponse, SearchResultItem
from app.services.embeddings import EmbeddingError, embed_texts
from app.services.retrieval import vector

logger = logging.getLogger(__name__)
router = APIRouter(tags=["search"])


def get_embedder() -> vector.Embedder:
    """Dependency so tests can replace the gateway with a fake embedder."""
    return embed_texts


@router.post("/search", response_model=SearchResponse)
def search(
    req: SearchRequest, db: Session = Depends(get_db), embed: vector.Embedder = Depends(get_embedder)
) -> SearchResponse:
    if req.mode != "vector":
        raise HTTPException(
            501, detail={"code": "mode_not_available", "message": f"mode '{req.mode}' is added in Session 6"}
        )
    if db.get(KnowledgeBase, req.kb_id) is None:
        raise HTTPException(404, detail={"code": "kb_not_found", "message": "knowledge base not found"})

    start = time.perf_counter()
    try:
        hits = vector.search(db, req.query, req.kb_id, req.top_k, req.filters, embed=embed)
    except EmbeddingError:
        logger.warning("search_embedding_failed", extra={"kb_id": str(req.kb_id)})
        raise HTTPException(
            503, detail={"code": "embedding_unavailable", "message": "embedding service unavailable, try again"}
        ) from None
    latency_ms = int((time.perf_counter() - start) * 1000)

    logger.info(
        "search",
        extra={"query_chars": len(req.query), "kb_id": str(req.kb_id), "top_k": req.top_k,
               "results": len(hits), "latency_ms": latency_ms},
    )
    results = [
        SearchResultItem(**hit.model_dump(exclude={"score"}), score=round(hit.score, 4), rank=rank)
        for rank, hit in enumerate(hits, start=1)
    ]
    return SearchResponse(
        query=req.query, kb_id=req.kb_id, mode=req.mode, top_k=req.top_k, latency_ms=latency_ms, results=results
    )

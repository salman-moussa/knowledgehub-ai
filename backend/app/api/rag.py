"""POST /api/rag/answer: a grounded answer with citations, not streamed (used by evaluation scripts and Swagger)."""

import logging
import time
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.chat import ERROR_STATUS
from app.config import get_settings
from app.db import get_db
from app.models import KnowledgeBase, User
from app.schemas import RagAnswerRequest, RagAnswerResponse, RagDebug, RagDebugHit, UsageOut
from app.services import rag
from app.services.embeddings import EmbeddingError
from app.services.llm import LLMError, LLMService, get_llm
from app.services.security import rbac
from app.services.security.auth import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter(tags=["rag"])


def build_debug(outcome: rag.RagOutcome, top_k: int) -> RagDebug:
    """Rung 3 of the debugging ladder: what was retrieved and what reached the model. Development only."""
    context = outcome.prepared.context
    return RagDebug(
        prompt_version=rag.prompt_version(),
        top_k=top_k,
        hits=[
            RagDebugHit(chunk_id=h.chunk_id, filename=h.filename, page_start=h.page_start, score=round(h.score, 4),
                        vector_score=None if h.vector_score is None else round(h.vector_score, 4))
            for h in outcome.prepared.hits
        ],
        context_sources=[s.n for s in context.sources] if context else [],
        context_tokens=context.token_count if context else 0,
        skipped_duplicates=context.skipped_duplicates if context else 0,
        skipped_budget=context.skipped_budget if context else 0,
        raw_answer=outcome.result.reply if outcome.result else None,
    )


@router.post("/rag/answer", response_model=RagAnswerResponse, response_model_exclude_unset=True)
def rag_answer(
    body: RagAnswerRequest,
    db: Session = Depends(get_db),
    llm: LLMService = Depends(get_llm),
    user: User = Depends(get_current_user),
) -> RagAnswerResponse:
    settings = get_settings()
    if db.get(KnowledgeBase, body.kb_id) is None:
        raise HTTPException(404, detail={"code": "kb_not_found", "message": "knowledge base not found"})
    # TODO(lab-09): allowed = rbac.allowed_kb_ids(user, db); rbac.require_kb_access(body.kb_id, allowed);
    # then pass allowed_kb_ids=allowed to rag.answer().

    start = time.perf_counter()
    try:
        outcome = rag.answer(db, llm, body.question, body.kb_id, top_k=body.top_k)
    except EmbeddingError:
        logger.warning("rag_embedding_failed", extra={"kb_id": str(body.kb_id)})
        raise HTTPException(
            503, detail={"code": "embedding_unavailable", "message": "embedding service unavailable, try again"}
        ) from None
    except LLMError as exc:
        logger.warning("rag_llm_failed", extra={"error_code": exc.code})
        status = ERROR_STATUS.get(type(exc), 502)
        raise HTTPException(status, detail={"code": exc.code, "message": exc.safe_message}) from exc
    latency_ms = int((time.perf_counter() - start) * 1000)

    final, result = outcome.final, outcome.result
    # Sizes and reasons only: never the question, the context or the answer text.
    logger.info(
        "rag_answer",
        extra={"question_chars": len(body.question), "kb_id": str(body.kb_id), "reason": final.reason,
               "citations": len(final.citations), "invalid_citations": len(final.invalid_citations),
               "latency_ms": latency_ms},
    )
    response = RagAnswerResponse(
        answer=final.answer,
        citations=final.citations,
        abstained=final.abstained,
        reason=final.reason,
        usage=UsageOut(**asdict(result.usage)) if result else None,
        cost_usd=result.cost_usd if result else 0.0,
        latency_ms=latency_ms,
    )
    if body.debug and settings.app_env == "development":  # debug exposes chunk text and scores
        response.debug = build_debug(outcome, body.top_k or settings.rag_top_k)
    return response

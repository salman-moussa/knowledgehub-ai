import logging
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.sse import EventSourceResponse, ServerSentEvent
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.schemas import ChatRequest, ChatResponse, UsageOut
from app.services import rag
from app.services.embeddings import EmbeddingError
from app.services.llm import (
    LLMAuthError,
    LLMError,
    LLMRateLimitError,
    LLMService,
    LLMTimeoutError,
    Usage,
    get_llm,
)
from app.services.security import rbac
from app.services.security.auth import NOT_AUTHENTICATED, get_optional_user
from app.services.security.guards import SentenceBuffer
from app.services.security.ratelimit import chat_rate_limit

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"
DEFAULT_TEMPERATURE = 0.2

ERROR_STATUS: dict[type[LLMError], int] = {
    LLMTimeoutError: 504,
    LLMAuthError: 502,
    LLMRateLimitError: 429,
}


def load_system_prompt() -> str:
    return (PROMPTS_DIR / "system_prompt.md").read_text(encoding="utf-8")


def build_messages(req: ChatRequest) -> list[dict[str, str]]:
    system = {"role": "system", "content": load_system_prompt()}
    return [system, *({"role": m.role, "content": m.content} for m in req.messages)]


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, llm: LLMService = Depends(get_llm)) -> ChatResponse:
    temperature = req.temperature if req.temperature is not None else DEFAULT_TEMPERATURE
    try:
        result = llm.chat(build_messages(req), temperature=temperature)
    except LLMError as exc:
        logger.warning("llm_call_failed", extra={"error_code": exc.code})
        status = ERROR_STATUS.get(type(exc), 502)
        raise HTTPException(status_code=status, detail={"code": exc.code, "message": exc.safe_message}) from exc
    usage = result.usage
    return ChatResponse(
        reply=result.reply,
        usage=UsageOut(
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            total_tokens=usage.total_tokens,
        ),
    )


def rag_access(
    req: ChatRequest, db: Session = Depends(get_db), user: User | None = Depends(get_optional_user)
) -> list[UUID] | None:
    """Checks for RAG mode, run as a dependency: the body of a streaming route runs after the 200 has been sent,
    so a 401 or 403 raised there could not reach the client. Plain chat (no kb_id) needs no login."""
    if req.kb_id is None:
        return None
    if user is None:
        raise HTTPException(401, detail=NOT_AUTHENTICATED, headers={"WWW-Authenticate": "Bearer"})
    allowed = rbac.allowed_kb_ids(user, db)
    rbac.require_kb_access(req.kb_id, allowed)
    return allowed


@router.post("/chat/stream", response_class=EventSourceResponse)
def chat_stream(
    req: ChatRequest,
    llm: LLMService = Depends(get_llm),
    db: Session = Depends(get_db),
    allowed_kb_ids: list[UUID] | None = Depends(rag_access),
    _: None = Depends(chat_rate_limit),  # after rag_access: a 401 wins over a 429
) -> Iterator[ServerSentEvent]:
    if req.kb_id is not None and allowed_kb_ids is not None:
        yield from rag_stream(db, llm, req.messages[-1].content, req.kb_id, allowed_kb_ids)
        return
    temperature = req.temperature if req.temperature is not None else DEFAULT_TEMPERATURE
    messages = build_messages(req)
    usage: Usage | None = None
    finish_reason: str | None = None
    try:
        for chunk in llm.stream_chat(messages, temperature=temperature):
            if chunk.text:
                yield ServerSentEvent(event="token", data={"text": chunk.text})
            if chunk.usage is not None:
                usage = chunk.usage
            if chunk.finish_reason is not None:
                finish_reason = chunk.finish_reason
    except LLMError as exc:
        logger.warning("llm_stream_failed", extra={"error_code": exc.code})
        yield ServerSentEvent(event="error", data={"code": exc.code, "message": exc.safe_message})
        return
    yield ServerSentEvent(
        event="done",
        data={"usage": asdict(usage) if usage else None, "finish_reason": finish_reason},
    )


NO_USAGE = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}


def rag_stream(
    db: Session, llm: LLMService, question: str, kb_id: UUID, allowed_kb_ids: list[UUID]
) -> Iterator[ServerSentEvent]:
    """RAG mode: token events, then exactly one citations event, then done. Errors end with one error event.

    Citations are validated once, on the full text: a marker can be split across two tokens ("[" then "3]").
    """
    try:
        prepared = rag.prepare(db, question, kb_id, allowed_kb_ids=allowed_kb_ids)
    except EmbeddingError:
        logger.warning("rag_embedding_failed", extra={"kb_id": str(kb_id)})
        yield ServerSentEvent(
            event="error", data={"code": "embedding_unavailable", "message": "embedding service unavailable, try again"}
        )
        return
    if prepared.abstain_reason is not None or prepared.context is None:
        logger.info("rag_stream", extra={"kb_id": str(kb_id), "reason": prepared.abstain_reason})
        yield ServerSentEvent(event="token", data={"text": rag.ABSTENTION})
        yield ServerSentEvent(event="citations", data={"citations": []})
        yield ServerSentEvent(
            event="done",
            data={"usage": NO_USAGE, "finish_reason": "stop", "abstained": True, "answer": rag.ABSTENTION},
        )
        return

    parts: list[str] = []
    usage: Usage | None = None
    finish_reason: str | None = None
    # A sent token cannot be recalled: tokens are held until a sentence ends and leave filtered (P2).
    buf = SentenceBuffer([s.hit.content for s in prepared.context.sources])
    try:
        for chunk in llm.stream_chat(prepared.messages, temperature=0.0):
            if chunk.text:
                parts.append(chunk.text)
                if safe := buf.push(chunk.text):
                    yield ServerSentEvent(event="token", data={"text": safe})
            if chunk.usage is not None:
                usage = chunk.usage
            if chunk.finish_reason is not None:
                finish_reason = chunk.finish_reason
    except LLMError as exc:
        logger.warning("llm_stream_failed", extra={"error_code": exc.code})
        yield ServerSentEvent(event="error", data={"code": exc.code, "message": exc.safe_message})
        return

    if rest := buf.flush():
        yield ServerSentEvent(event="token", data={"text": rest})
    final = rag.finalize("".join(parts), prepared.context)
    # The text was already sent, so an unverified citation is only labelled (P5); done carries the filtered text.
    final = rag.filtered(rag.with_verified(final, prepared.context), prepared.context)
    logger.info(
        "rag_stream",
        extra={"kb_id": str(kb_id), "reason": final.reason, "citations": len(final.citations),
               "invalid_citations": len(final.invalid_citations), "guard_flags": sorted(buf.flags)},
    )
    yield ServerSentEvent(event="citations", data={"citations": [c.model_dump(mode="json") for c in final.citations]})
    yield ServerSentEvent(
        event="done",
        data={"usage": asdict(usage) if usage else None, "finish_reason": finish_reason,
              "abstained": final.abstained, "answer": final.answer},
    )

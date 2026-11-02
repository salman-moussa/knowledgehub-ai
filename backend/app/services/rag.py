"""Grounded answers: retrieve, gate, build context, generate, cite (Lab 05).

A fixed pipeline, not an agent. Each stage has plain inputs and outputs, so each is tested alone with fakes.
"""
from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.schemas import Citation, RetrievalConfig, SearchHit
from app.services import llm as llm_service
from app.services.llm import ChatResult, LLMService, Usage, estimate_cost
from app.services.retrieval import hybrid
from app.services.retrieval.context import BuiltContext, build_context, validate_citations

APP_DIR = Path(__file__).resolve().parents[1]
PROMPTS_DIR = APP_DIR / "prompts"

ABSTENTION = "I could not find this in the selected knowledge base."

# Retrieval used for RAG answers: the course default, set by the instructor from the Lab 06 decision records.
RAG_RETRIEVAL = RetrievalConfig.model_validate_json((APP_DIR / "retrieval_default.json").read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Prepared:
    hits: list[SearchHit]
    context: BuiltContext | None
    messages: list[dict[str, str]]
    abstain_reason: str | None  # "low_score" or "no_context"; None = call the model


@dataclass(frozen=True)
class Final:
    answer: str
    citations: list[Citation]
    abstained: bool
    reason: str  # "answered", "low_score", "no_context", "model_not_found" or "no_valid_citation"
    invalid_citations: list[int]


@dataclass(frozen=True)
class RagOutcome:
    prepared: Prepared
    final: Final
    result: ChatResult | None  # None when the model was not called


def load_prompt(name: str) -> str:
    return (PROMPTS_DIR / name).read_text(encoding="utf-8")


def prompt_version() -> str:
    """The value of the first line of rag_prompt.md, "Version: rag-v1" -> "rag-v1"."""
    first_line = load_prompt("rag_prompt.md").partition("\n")[0]
    return first_line.removeprefix("Version:").strip() if first_line.startswith("Version:") else "unversioned"


def abstain(reason: str) -> Final:
    return Final(ABSTENTION, [], True, reason, [])


def build_messages(
    question: str, context: BuiltContext, history: list[dict[str, str]] | None = None
) -> list[dict[str, str]]:
    """System prompt, then the conversation window (Session 7), then the sources and the user's own question."""
    system = load_prompt("system_prompt.md") + "\n\n" + load_prompt("rag_prompt.md")
    user = f"<sources>\n{context.text}\n</sources>\n\nQuestion: {question}"
    window = [{"role": m["role"], "content": m["content"]} for m in history or []]
    return [{"role": "system", "content": system}, *window, {"role": "user", "content": user}]


def prepare(
    db: Session,
    question: str,
    kb_id: UUID,
    top_k: int | None = None,
    *,
    retrieval_query: str | None = None,
    history: list[dict[str, str]] | None = None,
) -> Prepared:
    """Retrieve with retrieval_query (the standalone rewrite) when given; the model always gets the question."""
    settings = get_settings()
    hits = hybrid.retrieve(db, retrieval_query or question, kb_id, top_k or settings.rag_top_k, RAG_RETRIEVAL)
    # RRF scores only order the hits. The gate needs a similarity, and a keyword match alone is not evidence.
    best = max((h.vector_score or 0.0 for h in hits), default=0.0)
    if best < settings.rag_min_score:
        return Prepared(hits, None, [], "low_score")
    context = build_context(hits, settings.rag_context_budget_tokens)
    if not context.sources:
        return Prepared(hits, context, [], "no_context")
    return Prepared(hits, context, build_messages(question, context, history), None)


def finalize(raw_answer: str, context: BuiltContext) -> Final:
    # Check abstention first: an abstention has no citations and would otherwise be labelled no_valid_citation.
    if ABSTENTION.lower().rstrip(".") in raw_answer.lower():
        return abstain("model_not_found")
    check = validate_citations(raw_answer, context.sources)
    if not check.citations:
        return Final(ABSTENTION, [], True, "no_valid_citation", check.invalid)
    return Final(check.text, check.citations, False, "answered", check.invalid)


def answer(
    db: Session,
    llm: LLMService,
    question: str,
    kb_id: UUID,
    history: list[dict[str, str]] | None = None,   # used from Session 7
    *,
    top_k: int | None = None,
) -> RagOutcome:
    prepared = prepare(db, question, kb_id, top_k, history=history)
    if prepared.abstain_reason is not None or prepared.context is None:
        return RagOutcome(prepared, abstain(prepared.abstain_reason or "no_context"), None)
    result = llm.chat(prepared.messages, temperature=0.0)
    return RagOutcome(prepared, finalize(result.reply, prepared.context), result)


def _usage(usage: Usage | None, start: float) -> dict[str, Any]:
    """The usage fields stored on an assistant message (columns tokens_in, tokens_out, latency_ms, cost_usd)."""
    usage = usage or Usage(0, 0, 0)
    return {
        "tokens_in": usage.prompt_tokens,
        "tokens_out": usage.completion_tokens,
        "latency_ms": int((time.perf_counter() - start) * 1000),
        "cost_usd": estimate_cost(usage),
    }


def stream_answer(
    question: str,
    kb_id: UUID,
    *,
    history: list[dict[str, str]] | None = None,
    retrieval_query: str | None = None,
) -> Iterator[tuple[str, Any]]:
    """One conversation turn (Session 7): retrieve with retrieval_query, answer the question with the history window.

    Yields ("token", text) pieces, then ("answer", validated_text), ("citations", [citation dicts]) and finally
    ("usage", {"tokens_in", "tokens_out", "latency_ms", "cost_usd"}). An abstention yields the abstention text as
    one token, no citations and zero tokens. Raises LLMError (generation) and EmbeddingError (retrieval).
    """
    start = time.perf_counter()
    with SessionLocal() as db:
        prepared = prepare(db, question, kb_id, history=history, retrieval_query=retrieval_query)
    if prepared.abstain_reason is not None or prepared.context is None:
        yield "token", ABSTENTION
        yield "answer", ABSTENTION
        yield "citations", []
        yield "usage", _usage(None, start)
        return

    parts: list[str] = []
    usage: Usage | None = None
    for chunk in llm_service.get_llm().stream_chat(prepared.messages, temperature=0.0):
        if chunk.text:
            parts.append(chunk.text)
            yield "token", chunk.text
        if chunk.usage is not None:
            usage = chunk.usage
    final = finalize("".join(parts), prepared.context)
    yield "answer", final.answer
    yield "citations", [c.model_dump(mode="json") for c in final.citations]
    yield "usage", _usage(usage, start)

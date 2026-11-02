"""Grounded answers: retrieve, gate, build context, generate, cite (Lab 05).

A fixed pipeline, not an agent. Each stage has plain inputs and outputs, so each is tested alone with fakes.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import get_settings
from app.schemas import Citation, RetrievalConfig, SearchHit
from app.services.llm import ChatResult, LLMService
from app.services.retrieval import hybrid
from app.services.retrieval.context import BuiltContext, build_context, validate_citations

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"

ABSTENTION = "I could not find this in the selected knowledge base."

# Retrieval used for RAG answers (Lab 06, Standard tier): hybrid, c600, candidate_k 20, equal weights, "any".
# Session 7 replaces it with the course default chosen from the decision records.
RAG_RETRIEVAL = RetrievalConfig(squad="rag-default", mode="hybrid")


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


def build_messages(question: str, context: BuiltContext) -> list[dict[str, str]]:
    system = load_prompt("system_prompt.md") + "\n\n" + load_prompt("rag_prompt.md")
    user = f"<sources>\n{context.text}\n</sources>\n\nQuestion: {question}"
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def prepare(db: Session, question: str, kb_id: UUID, top_k: int | None = None) -> Prepared:
    settings = get_settings()
    hits = hybrid.retrieve(db, question, kb_id, top_k or settings.rag_top_k, RAG_RETRIEVAL)
    # RRF scores only order the hits. The gate needs a similarity, and a keyword match alone is not evidence.
    best = max((h.vector_score or 0.0 for h in hits), default=0.0)
    if best < settings.rag_min_score:
        return Prepared(hits, None, [], "low_score")
    context = build_context(hits, settings.rag_context_budget_tokens)
    if not context.sources:
        return Prepared(hits, context, [], "no_context")
    return Prepared(hits, context, build_messages(question, context), None)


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
    prepared = prepare(db, question, kb_id, top_k)
    if prepared.abstain_reason is not None or prepared.context is None:
        return RagOutcome(prepared, abstain(prepared.abstain_reason or "no_context"), None)
    result = llm.chat(prepared.messages, temperature=0.0)
    return RagOutcome(prepared, finalize(result.reply, prepared.context), result)

"""Grounded answers: retrieve, gate, build context, generate, cite (Lab 05).

A fixed pipeline, not an agent. Each stage has plain inputs and outputs, so each is tested alone with fakes.
Session 8: a conversation turn of a user whose role has tools runs the generation step through the bounded tool
loop (tools.dispatcher.run()); everything before it (retrieval, gate, sources) stays the same.
"""
from __future__ import annotations

import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import User
from app.schemas import Citation, RetrievalConfig, SearchHit
from app.services import llm as llm_service
from app.services.llm import ChatResult, LLMResult, LLMService, Usage, estimate_cost
from app.services.retrieval import hybrid
from app.services.retrieval.context import BuiltContext, build_context, validate_citations
from app.services.security.guards import SentenceBuffer, filter_output, verify_citations
from app.services.tools import dispatcher, registry

APP_DIR = Path(__file__).resolve().parents[1]
PROMPTS_DIR = APP_DIR / "prompts"

ABSTENTION = "I could not find this in the selected knowledge base."
NO_SOURCES = "(no document in the selected knowledge base matched this question)"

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
    reason: str  # "answered", "low_score", "no_context", "model_not_found", "no_valid_citation" or
    #              "unverified_citations" (Session 10)
    #              tool turns (Session 8) also: "tool_answer" or "no_sources"
    invalid_citations: list[int]
    guard_flags: list[str] = field(default_factory=list)  # Session 10: what filter_output() removed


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
    question: str, context: BuiltContext | None, history: list[dict[str, str]] | None = None
) -> list[dict[str, str]]:
    """System prompt, then the conversation window (Session 7), then the sources and the user's own question.

    context=None (tool turns only, Session 8): no source passed the gate, so the sources block says so.
    """
    system = load_prompt("system_prompt.md") + "\n\n" + load_prompt("rag_prompt.md")
    sources = context.text if context is not None else NO_SOURCES
    user = f"<sources>\n{sources}\n</sources>\n\nQuestion: {question}"
    window = [{"role": m["role"], "content": m["content"]} for m in history or []]
    return [{"role": "system", "content": system}, *window, {"role": "user", "content": user}]


def prepare(
    db: Session,
    question: str,
    kb_id: UUID,
    top_k: int | None = None,
    *,
    allowed_kb_ids: list[UUID],
    retrieval_query: str | None = None,
    history: list[dict[str, str]] | None = None,
) -> Prepared:
    """Retrieve with retrieval_query (the standalone rewrite) when given; the model always gets the question."""
    settings = get_settings()
    hits = hybrid.retrieve(db, retrieval_query or question, kb_id, top_k or settings.rag_top_k, RAG_RETRIEVAL,
                           allowed_kb_ids=allowed_kb_ids)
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


def finalize_tool_turn(raw_answer: str, context: BuiltContext | None, used_tools: bool) -> Final:
    """Session 8: the answer of a turn that offered tools.

    Document facts still need valid [n] markers. A turn that called a tool (live data, or a refusal after
    permission_denied) or that had no source at all ("I cannot access that data") keeps the model's text.
    With sources but no valid citation and no tool call, the Session 5 rule applies: abstain.
    """
    if not used_tools and ABSTENTION.lower().rstrip(".") in raw_answer.lower():
        return abstain("model_not_found")
    check = validate_citations(raw_answer, context.sources if context is not None else [])
    if check.citations:
        return Final(check.text, check.citations, False, "answered", check.invalid)
    if not check.text:
        return abstain("no_context")
    if used_tools:
        return Final(check.text, [], False, "tool_answer", check.invalid)
    if context is None:
        return Final(check.text, [], False, "no_sources", check.invalid)
    return Final(ABSTENTION, [], True, "no_valid_citation", check.invalid)


def chunk_texts(context: BuiltContext | None) -> list[str]:
    """The full text of every source sent to the model: what filter_output() compares links and emails with."""
    return [s.hit.content for s in context.sources] if context is not None else []


def with_verified(final: Final, context: BuiltContext | None) -> Final:
    """P5: set Citation.verified from verify_citations(). The answer text is not changed (streaming)."""
    if not final.citations or context is None:
        return final
    checks = verify_citations(final.answer, {s.n: s.hit.content for s in context.sources})
    cited = [c.model_copy(update={"verified": checks[c.n].supported if c.n in checks else False})
             for c in final.citations]
    return replace(final, citations=cited)


def drop_unverified(final: Final) -> Final:
    """P5 for non-streamed answers: remove unverified markers and citations; abstain when none is left."""
    bad = {c.n for c in final.citations if c.verified is False}
    if not bad:
        return final
    kept = [c for c in final.citations if c.verified is not False]
    if not kept:
        return Final(ABSTENTION, [], True, "unverified_citations", final.invalid_citations)
    text = re.sub(r"\s*\[(\d+)\]", lambda m: "" if int(m.group(1)) in bad else m.group(0), final.answer)
    return replace(final, answer=text.strip(), citations=kept)


def filtered(final: Final, context: BuiltContext | None) -> Final:
    """P2: the output filter on the final text, with its flags."""
    result = filter_output(final.answer, chunk_texts(context))
    return replace(final, answer=result.text, guard_flags=sorted(result.flags))


def answer(
    db: Session,
    llm: LLMService,
    question: str,
    kb_id: UUID,
    history: list[dict[str, str]] | None = None,   # used from Session 7
    *,
    allowed_kb_ids: list[UUID],
    top_k: int | None = None,
) -> RagOutcome:
    prepared = prepare(db, question, kb_id, top_k, allowed_kb_ids=allowed_kb_ids, history=history)
    if prepared.abstain_reason is not None or prepared.context is None:
        return RagOutcome(prepared, abstain(prepared.abstain_reason or "no_context"), None)
    result = llm.chat(prepared.messages, temperature=0.0)
    final = finalize(result.reply, prepared.context)
    # P5 first (on the model's own words), then P2 on what is left
    final = filtered(drop_unverified(with_verified(final, prepared.context)), prepared.context)
    return RagOutcome(prepared, final, result)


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
    allowed_kb_ids: list[UUID],
    history: list[dict[str, str]] | None = None,
    retrieval_query: str | None = None,
    user: User | None = None,
) -> Iterator[tuple[str, Any]]:
    """One conversation turn (Session 7): retrieve with retrieval_query, answer the question with the history window.

    Yields ("token", text) pieces, then ("answer", validated_text), ("citations", [citation dicts]) and finally
    ("usage", {"tokens_in", "tokens_out", "latency_ms", "cost_usd"}). An abstention yields the abstention text as
    one token, no citations and zero tokens. Raises LLMError (generation) and EmbeddingError (retrieval).

    Session 8: when `user` has tools (registry.schemas_for(user.role)), the turn goes through dispatcher.run():
    one ("tool_call", event) item per executed call comes first, then the final answer as ONE token item.
    """
    start = time.perf_counter()
    with SessionLocal() as db:
        prepared = prepare(db, question, kb_id, allowed_kb_ids=allowed_kb_ids, history=history,
                           retrieval_query=retrieval_query)
    if user is not None and registry.schemas_for(user.role):
        yield from _answer_with_tools(question, prepared, history, user, start)
        return
    if prepared.abstain_reason is not None or prepared.context is None:
        yield "token", ABSTENTION
        yield "answer", ABSTENTION
        yield "citations", []
        yield "usage", _usage(None, start)
        return

    parts: list[str] = []
    usage: Usage | None = None
    buf = SentenceBuffer(chunk_texts(prepared.context))  # P2: nothing unfiltered leaves the server
    for chunk in llm_service.get_llm().stream_chat(prepared.messages, temperature=0.0):
        if chunk.text:
            parts.append(chunk.text)
            if safe := buf.push(chunk.text):
                yield "token", safe
        if chunk.usage is not None:
            usage = chunk.usage
    if rest := buf.flush():
        yield "token", rest
    final = filtered(with_verified(finalize("".join(parts), prepared.context), prepared.context),
                     prepared.context)
    yield "answer", final.answer
    yield "citations", [c.model_dump(mode="json") for c in final.citations]
    yield "usage", _usage(usage, start)


def _answer_with_tools(
    question: str, prepared: Prepared, history: list[dict[str, str]] | None, user: User, start: float
) -> Iterator[tuple[str, Any]]:
    """The generation step of a tool turn: the same messages as a document turn, handed to the tool loop.

    Sources below the gate are not sent (the model is told no document matched), but the model is still called,
    because a live-data question has no document answer. The final answer is not streamed token by token.
    """
    context = prepared.context if prepared.abstain_reason is None else None
    messages = prepared.messages if context is not None else build_messages(question, None, history)
    usages: list[Usage] = []

    def chat(convo: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> LLMResult:
        result = llm_service.chat(convo, temperature=0.0, tools=tools)
        usages.append(result.usage)
        return result

    used_tools = False
    text = ""
    for event in dispatcher.run(messages, user, chat=chat):
        if event["type"] == "tool_call":
            used_tools = True
            yield "tool_call", {key: value for key, value in event.items() if key != "type"}
        else:
            text = event["text"]
    final = filtered(with_verified(finalize_tool_turn(text, context, used_tools), context), context)
    total = Usage(
        sum(u.prompt_tokens for u in usages),
        sum(u.completion_tokens for u in usages),
        sum(u.total_tokens for u in usages),
    )
    yield "token", final.answer
    yield "answer", final.answer
    yield "citations", [c.model_dump(mode="json") for c in final.citations]
    yield "usage", _usage(total if usages else None, start)

"""Turn ranked search hits into the numbered context the model reads (Lab 05)."""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.schemas import Citation, SearchHit
from app.services.ingestion.chunk import count_tokens
from app.services.security.guards import wrap_untrusted

SEPARATOR = "\n\n---\n\n"
_WS = re.compile(r"\s+")


@dataclass(frozen=True)
class ContextSource:
    n: int
    hit: SearchHit


@dataclass(frozen=True)
class BuiltContext:
    text: str
    sources: list[ContextSource]
    token_count: int
    skipped_duplicates: int
    skipped_budget: int


def pages_label(page_start: int, page_end: int | None) -> str:
    if page_end is None or page_end == page_start:
        return f"page {page_start}"
    return f"pages {page_start}-{page_end}"


def source_header(n: int, hit: SearchHit) -> str:
    parts = [f"[{n}] {hit.filename}"]
    if hit.page_start is not None:          # DOCX, TXT and CSV have no pages (Lab 3)
        parts.append(pages_label(hit.page_start, hit.page_end))
    if hit.section:
        parts.append(f'section "{hit.section}"')
    return ", ".join(parts)


def _normalise(text: str) -> str:
    return _WS.sub(" ", text).strip().lower()


def build_context(hits: list[SearchHit], budget_tokens: int) -> BuiltContext:
    """Hits arrive best-first. Keep that order; [1] is the best evidence."""
    seen_ids: set[int] = set()
    seen_text: set[str] = set()
    blocks: list[str] = []
    sources: list[ContextSource] = []
    skipped_duplicates = 0
    skipped_budget = 0

    for hit in hits:
        key = _normalise(hit.content)
        if hit.chunk_id in seen_ids or key in seen_text:
            skipped_duplicates += 1
            continue
        n = len(sources) + 1  # accepted sources only, so numbers have no gaps
        # TODO(lab-10) P1: replace the numbered header with wrap_untrusted(n, hit.filename, pages, hit.section,
        # hit.content.strip()), where pages is "12" or "3-4" ("" when the chunk has no page). The blocks stay
        # inside the one <sources> block that rag.build_messages() adds.
        block = f"{source_header(n, hit)}\n{hit.content.strip()}"
        if count_tokens(SEPARATOR.join([*blocks, block])) > budget_tokens:
            skipped_budget += 1
            continue  # a smaller, lower-ranked chunk may still fit
        blocks.append(block)
        sources.append(ContextSource(n=n, hit=hit))
        seen_ids.add(hit.chunk_id)
        seen_text.add(key)

    text = SEPARATOR.join(blocks)
    return BuiltContext(
        text=text,
        sources=sources,
        token_count=count_tokens(text) if text else 0,
        skipped_duplicates=skipped_duplicates,
        skipped_budget=skipped_budget,
    )


SNIPPET_CHARS = 200
_MARKER = re.compile(r"\[(\d{1,2}(?:\s*,\s*\d{1,2})*)\]")  # [1], [12], [1, 3]; not [2026]
_SPACE_BEFORE_PUNCT = re.compile(r"[ \t]+([.,;:!?])")


@dataclass(frozen=True)
class CitationCheck:
    text: str                  # the answer with invalid markers removed and grouped markers split
    citations: list[Citation]  # first-use order, each source once
    invalid: list[int]         # cited numbers that were not sent, in order of appearance


def to_citation(source: ContextSource) -> Citation:
    hit = source.hit
    snippet = _WS.sub(" ", hit.content).strip()
    if len(snippet) > SNIPPET_CHARS:
        snippet = snippet[: SNIPPET_CHARS - 3].rstrip() + "..."
    return Citation(
        n=source.n,
        document_id=hit.document_id,
        filename=hit.filename,
        page_start=hit.page_start,
        page_end=hit.page_end,
        chunk_id=hit.chunk_id,
        snippet=snippet,
    )


def validate_citations(answer: str, sources: list[ContextSource]) -> CitationCheck:
    """Keep markers that point to a source that was sent; remove and report the others. Never remap a number."""
    by_n = {s.n: s for s in sources}
    order: list[int] = []
    invalid: list[int] = []

    def replace(match: re.Match[str]) -> str:
        numbers = [int(part) for part in match.group(1).split(",")]
        kept = [n for n in numbers if n in by_n]
        invalid.extend(n for n in numbers if n not in by_n)
        for n in kept:
            if n not in order:  # a list, not a set: the UI follows the reading order
                order.append(n)
        return "".join(f"[{n}]" for n in kept)

    cleaned = _SPACE_BEFORE_PUNCT.sub(r"\1", _MARKER.sub(replace, answer)).strip()
    return CitationCheck(text=cleaned, citations=[to_citation(by_n[n]) for n in order], invalid=invalid)

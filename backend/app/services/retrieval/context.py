"""Turn ranked search hits into the numbered context the model reads (Lab 05)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.schemas import SearchHit
from app.services.ingestion.chunk import count_tokens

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
        # TODO(lab-05) 1: skip (and count) a hit whose chunk_id or normalised text was already accepted
        # TODO(lab-05) 2: n = the next consecutive number (based on accepted sources, not the loop index)
        # TODO(lab-05) 3: block = header line + "\n" + stripped chunk content
        # TODO(lab-05) 4: if the joined text of blocks + this block exceeds budget_tokens: count and continue
        # TODO(lab-05) 5: accept: append block and ContextSource, remember id and text
        raise NotImplementedError("TODO(lab-05)")

    text = SEPARATOR.join(blocks)
    return BuiltContext(
        text=text,
        sources=sources,
        token_count=count_tokens(text) if text else 0,
        skipped_duplicates=skipped_duplicates,
        skipped_budget=skipped_budget,
    )


def validate_citations(answer: str, sources: list[ContextSource]) -> Any:
    """Temporary stub so rag.py can import it. Step 5 (Prompt F.1) replaces it with the real validator."""
    raise NotImplementedError("TODO(lab-05) step 5: validate_citations() is generated with Prompt F.1")

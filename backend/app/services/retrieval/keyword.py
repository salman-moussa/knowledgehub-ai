"""Keyword (full-text) search with PostgreSQL tsvector and websearch_to_tsquery (Lab 06, pair A)."""
from __future__ import annotations

import re
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas import SearchHit

_WORD = re.compile(r"\w[\w-]*")   # keeps codes like TL-55 and MER-HR-014 together

# TODO(lab-09): in KEYWORD_SQL replace "c.kb_id = :kb_id" with the conditions
#   c.kb_id = ANY(:allowed_kb_ids) AND (CAST(:kb_id AS uuid) IS NULL OR c.kb_id = CAST(:kb_id AS uuid))
# next to c.tsv @@ q, and select c.kb_id.
KEYWORD_SQL = text(
    """
    SELECT c.id AS chunk_id, c.document_id, d.filename, c.page_start, c.page_end,
           c.section, c.content, ts_rank_cd(c.tsv, q, 32) AS score
    FROM chunks AS c
    JOIN documents AS d ON d.id = c.document_id
    CROSS JOIN websearch_to_tsquery('english', :query) AS q
    WHERE c.kb_id = :kb_id
      AND d.status = 'indexed'
      AND c.tsv @@ q
    ORDER BY score DESC, c.id
    LIMIT :top_k
    """
)


def to_query_text(question: str, match: Literal["any", "all"]) -> str:
    """'all': pass the question as typed (websearch syntax, AND between words).
    'any': join the words with ' or ' so a chunk needs only some of them."""
    return question if match == "all" else " or ".join(_WORD.findall(question))


def search(
    db: Session,
    query: str,
    kb_id: UUID | None = None,
    top_k: int = 10,
    *,
    allowed_kb_ids: list[UUID] | None = None,  # TODO(lab-09): required (no default), used in the SQL
    match: Literal["any", "all"] = "any",
) -> list[SearchHit]:
    # TODO(lab-09): if allowed_kb_ids is empty, return [] at once (fail closed).
    query_text = to_query_text(query, match)
    if not query_text.strip():
        return []
    rows = db.execute(KEYWORD_SQL, {"query": query_text, "kb_id": kb_id, "top_k": top_k}).mappings()
    return [SearchHit(**row, keyword_rank=rank) for rank, row in enumerate(rows, start=1)]

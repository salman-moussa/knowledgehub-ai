"""Keyword (full-text) search with PostgreSQL tsvector and websearch_to_tsquery (Lab 06, pair A)."""
from __future__ import annotations

import re
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas import SearchHit

_WORD = re.compile(r"\w[\w-]*")   # keeps codes like TL-55 and MER-HR-014 together

KEYWORD_SQL = text(
    """
    SELECT c.id AS chunk_id, c.document_id, c.kb_id, d.filename, c.page_start, c.page_end,
           c.section, c.content, ts_rank_cd(c.tsv, q, 32) AS score
    FROM chunks AS c
    JOIN documents AS d ON d.id = c.document_id
    CROSS JOIN websearch_to_tsquery('english', :query) AS q
    WHERE c.tsv @@ q
      AND c.kb_id = ANY(:allowed_kb_ids)
      AND (CAST(:kb_id AS uuid) IS NULL OR c.kb_id = CAST(:kb_id AS uuid))
      AND d.status = 'indexed'
      AND NOT EXISTS (  -- only the newest indexed version of a file (capstone versioning, as in vector.py)
          SELECT 1 FROM documents AS newer
          WHERE newer.kb_id = d.kb_id AND newer.filename = d.filename AND newer.version > d.version
            AND newer.status = 'indexed')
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
    allowed_kb_ids: list[UUID],
    match: Literal["any", "all"] = "any",
) -> list[SearchHit]:
    """Full-text matches among the knowledge bases in allowed_kb_ids (required); kb_id narrows to one of them."""
    query_text = to_query_text(query, match)
    if not allowed_kb_ids or not query_text.strip():
        return []
    params = {"query": query_text, "allowed_kb_ids": list(allowed_kb_ids), "kb_id": kb_id, "top_k": top_k}
    rows = db.execute(KEYWORD_SQL, params).mappings()
    return [SearchHit(**row, keyword_rank=rank) for rank, row in enumerate(rows, start=1)]

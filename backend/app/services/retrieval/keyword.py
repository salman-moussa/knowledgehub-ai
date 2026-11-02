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
    -- TODO(lab-06): select chunk_id, document_id, filename, page_start, page_end, section,
    -- content and ts_rank_cd(c.tsv, q, 32) AS score
    -- FROM chunks c JOIN documents d, CROSS JOIN websearch_to_tsquery('english', :query) AS q
    -- WHERE: the KB, indexed documents only, and c.tsv @@ q
    -- ORDER BY score DESC, then c.id for a deterministic order; LIMIT :top_k
    """
)


def to_query_text(question: str, match: Literal["any", "all"]) -> str:
    """'all': pass the question as typed (websearch syntax, AND between words).
    'any': join the words with ' or ' so a chunk needs only some of them."""
    # TODO(lab-06)
    raise NotImplementedError("TODO(lab-06)")


def search(
    db: Session,
    query: str,
    kb_id: UUID,
    top_k: int = 10,
    *,
    match: Literal["any", "all"] = "any",
) -> list[SearchHit]:
    # TODO(lab-06): build the query text; return [] if it is blank;
    # execute KEYWORD_SQL with bound parameters; set keyword_rank = 1, 2, 3, ...
    raise NotImplementedError("TODO(lab-06)")

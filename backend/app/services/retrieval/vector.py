"""Vector similarity search with raw SQL."""
from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas import SearchFilters, SearchHit
from app.services.embeddings import embed_texts, to_pgvector

Embedder = Callable[[list[str]], list[list[float]]]


def search(db: Session, query: str, kb_id: UUID, top_k: int = 5,
           filters: SearchFilters | None = None, *,
           embed: Embedder = embed_texts) -> list[SearchHit]:
    [qvec] = embed([query])
    where = ["c.kb_id = :kb_id", "d.status = 'indexed'", "c.embedding IS NOT NULL"]
    params: dict[str, object] = {"qvec": to_pgvector(qvec), "kb_id": kb_id, "top_k": top_k}
    # TODO(lab-04) A: if filters and filters.filenames, append the fixed fragment
    #   "d.filename = ANY(:filenames)" and add params["filenames"].
    # TODO(lab-04) B: write the SQL with text(f"""...""") selecting
    #   c.id AS chunk_id, c.document_id, d.filename, c.page_start, c.page_end,
    #   c.section, c.content, 1 - (c.embedding <=> CAST(:qvec AS vector)) AS score
    #   FROM chunks c JOIN documents d ON d.id = c.document_id
    #   WHERE {" AND ".join(where)}
    #   ORDER BY c.embedding <=> CAST(:qvec AS vector)  LIMIT :top_k
    # TODO(lab-04) C: rows = db.execute(sql, params).mappings().all()
    #   return [SearchHit(**row) for row in rows]
    raise NotImplementedError

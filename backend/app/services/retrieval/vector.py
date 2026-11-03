"""Vector similarity search with raw SQL."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import Chunk as ChunkRow
from app.models import Document
from app.schemas import SearchFilters, SearchHit
from app.services.embeddings import embed_texts, to_pgvector

if TYPE_CHECKING:
    from app.services.ingestion.chunk import Chunk

Embedder = Callable[[list[str]], list[list[float]]]


# A version is superseded once a newer version of the same file in the same KB is indexed (capstone versioning).
LATEST_VERSION = """NOT EXISTS (
    SELECT 1 FROM documents AS newer
    WHERE newer.kb_id = d.kb_id AND newer.filename = d.filename AND newer.version > d.version
      AND newer.status = 'indexed')"""


def search(db: Session, query: str, kb_id: UUID | None = None, top_k: int = 5,
           filters: SearchFilters | None = None, *,
           allowed_kb_ids: list[UUID],
           embed: Embedder | None = None) -> list[SearchHit]:
    """Nearest chunks among the knowledge bases in allowed_kb_ids (required: forgetting it is a TypeError).
    kb_id narrows the search to one of them; None searches all of them."""
    if not allowed_kb_ids:
        return []  # fail closed, without a database round trip
    [qvec] = (embed or embed_texts)([query])  # embed_texts is looked up at call time, so tests can replace it
    # Permission first, in the same query that ranks: forbidden chunks never compete and never leave the database.
    where = [
        "c.kb_id = ANY(:allowed_kb_ids)",
        "(CAST(:kb_id AS uuid) IS NULL OR c.kb_id = CAST(:kb_id AS uuid))",
        "d.status = 'indexed'",
        LATEST_VERSION,
        "c.embedding IS NOT NULL",
    ]
    params: dict[str, object] = {"qvec": to_pgvector(qvec), "allowed_kb_ids": list(allowed_kb_ids), "kb_id": kb_id,
                                 "top_k": top_k}
    if filters and filters.filenames:
        where.append("d.filename = ANY(:filenames)")
        params["filenames"] = filters.filenames
    # Only fixed fragments from this file go into the f-string; every value is a bound parameter.
    sql = text(f"""
        SELECT c.id AS chunk_id, c.document_id, c.kb_id, d.filename,
               c.page_start, c.page_end, c.section, c.content,
               1 - (c.embedding <=> CAST(:qvec AS vector)) AS score
        FROM chunks AS c
        JOIN documents AS d ON d.id = c.document_id
        WHERE {" AND ".join(where)}
        ORDER BY c.embedding <=> CAST(:qvec AS vector)
        LIMIT :top_k
    """)
    rows = db.execute(sql, params).mappings().all()
    # Lab 06: keep the similarity and the rank, so hybrid fusion and the RAG gate can still read them.
    return [SearchHit(**row, vector_score=row["score"], vector_rank=rank) for rank, row in enumerate(rows, start=1)]


def store_chunks(db: Session, document: Document, chunks: Sequence[Chunk], vectors: Sequence[list[float]]) -> None:
    """Provided (Session 9). Insert the chunks of `document` with their vectors. Does not commit."""
    db.add_all(
        ChunkRow(
            document_id=document.id,
            kb_id=document.kb_id,
            chunk_index=c.chunk_index,
            content=c.content,
            token_count=c.token_count,
            page_start=c.page_start,
            page_end=c.page_end,
            section=c.section,
            meta=c.metadata,
            embedding=list(v),
        )
        for c, v in zip(chunks, vectors, strict=True)
    )

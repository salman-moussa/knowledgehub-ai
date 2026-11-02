"""vector.search against PostgreSQL with hand-made vectors (rolled back after each test). No API calls."""

import math
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import Chunk, Document
from app.schemas import SearchFilters
from app.services.retrieval import vector

pytestmark = pytest.mark.db

DIM = 768


def one_hot(*positions: int) -> list[float]:
    """Unit vector with equal weight on the given positions."""
    vec = [0.0] * DIM
    for p in positions:
        vec[p] = 1.0 / math.sqrt(len(positions))
    return vec


def query_embedder(texts: list[str]) -> list[list[float]]:
    """Every query points along axis 0."""
    return [one_hot(0) for _ in texts]


@pytest.fixture
def kb_products(db_session: Session) -> UUID:
    return db_session.execute(text("SELECT id FROM knowledge_bases WHERE name = 'Products'")).scalar_one()


def add_document(db: Session, kb_id: UUID, filename: str, status: str = "indexed") -> Document:
    doc = Document(kb_id=kb_id, filename=filename, mime_type="text/plain", sha256=filename, status=status)
    db.add(doc)
    db.flush()
    return doc


def add_chunk(db: Session, doc: Document, index: int, embedding: list[float] | None) -> int:
    chunk = Chunk(document_id=doc.id, kb_id=doc.kb_id, chunk_index=index, content=f"{doc.filename} chunk {index}",
                  token_count=4, embedding=embedding)
    db.add(chunk)
    db.flush()
    return chunk.id


def test_search_returns_top_k_sorted_by_score(db_session: Session, kb_general: UUID) -> None:
    doc = add_document(db_session, kb_general, "manual.txt")
    far = add_chunk(db_session, doc, 0, one_hot(1))         # similarity 0
    close = add_chunk(db_session, doc, 1, one_hot(0, 1))    # similarity 0.7071
    exact = add_chunk(db_session, doc, 2, one_hot(0))       # similarity 1
    hits = vector.search(db_session, "any query", kb_general,
                         allowed_kb_ids=[kb_general], top_k=2, embed=query_embedder)
    assert [h.chunk_id for h in hits] == [exact, close]
    assert hits[0].score == pytest.approx(1.0, abs=1e-6)
    assert hits[1].score == pytest.approx(1 / math.sqrt(2), abs=1e-6)
    assert hits[0].filename == "manual.txt" and hits[0].document_id == doc.id
    assert far not in [h.chunk_id for h in hits]


def test_search_respects_kb_filter(db_session: Session, kb_general: UUID, kb_products: UUID) -> None:
    general_chunk = add_chunk(db_session, add_document(db_session, kb_general, "leave.txt"), 0, one_hot(0, 1))
    products_chunk = add_chunk(db_session, add_document(db_session, kb_products, "respirator.txt"), 0, one_hot(0))
    general_hits = vector.search(db_session, "q", kb_general,
                                 allowed_kb_ids=[kb_general], top_k=5, embed=query_embedder)
    assert [h.chunk_id for h in general_hits] == [general_chunk]  # the closer Products chunk never appears
    products_hits = vector.search(db_session, "q", kb_products,
                                  allowed_kb_ids=[kb_products], top_k=5, embed=query_embedder)
    assert [h.chunk_id for h in products_hits] == [products_chunk]


def test_search_filename_filter(db_session: Session, kb_general: UUID) -> None:
    add_chunk(db_session, add_document(db_session, kb_general, "a.txt"), 0, one_hot(0))
    wanted = add_chunk(db_session, add_document(db_session, kb_general, "b.txt"), 0, one_hot(0, 1))
    filters = SearchFilters(filenames=["b.txt"])
    hits = vector.search(db_session, "q", kb_general,
                         allowed_kb_ids=[kb_general], top_k=5, filters=filters, embed=query_embedder)
    assert [(h.chunk_id, h.filename) for h in hits] == [(wanted, "b.txt")]


def test_search_skips_chunks_without_embedding(db_session: Session, kb_general: UUID) -> None:
    doc = add_document(db_session, kb_general, "half_done.txt")
    add_chunk(db_session, doc, 0, None)
    embedded = add_chunk(db_session, doc, 1, one_hot(1))
    hits = vector.search(db_session, "q", kb_general, allowed_kb_ids=[kb_general], top_k=5, embed=query_embedder)
    assert [h.chunk_id for h in hits] == [embedded]


def test_search_skips_failed_documents(db_session: Session, kb_general: UUID) -> None:
    add_chunk(db_session, add_document(db_session, kb_general, "broken.txt", status="failed"), 0, one_hot(0))
    good = add_chunk(db_session, add_document(db_session, kb_general, "good.txt"), 0, one_hot(1))
    hits = vector.search(db_session, "q", kb_general, allowed_kb_ids=[kb_general], top_k=5, embed=query_embedder)
    assert [h.chunk_id for h in hits] == [good]

"""keyword.search against PostgreSQL full-text search (Lab 06, pair A). Rolled back after each test. No API calls."""

from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import Chunk, Document
from app.services.retrieval import keyword

pytestmark = pytest.mark.db

CALIBRATION = "8.1 Calibration interval. Calibrate the TL-55 every 12 months or 5,000 cycles, whichever comes first."
CARE = "11 Care and maintenance. Wipe the TL-55 after use and store it at its lowest setting."
HX_SCHEDULE = "9. Maintenance schedule. Replace HX-200 cartridges every 40 hours. Inspection interval: before each use."


@pytest.fixture
def kb_products(db_session: Session) -> UUID:
    return db_session.execute(text("SELECT id FROM knowledge_bases WHERE name = 'Products'")).scalar_one()


def add_document(db: Session, kb_id: UUID, filename: str, status: str = "indexed") -> Document:
    doc = Document(kb_id=kb_id, filename=filename, mime_type="application/pdf", sha256=filename, status=status)
    db.add(doc)
    db.flush()
    return doc


def add_chunk(db: Session, doc: Document, index: int, content: str, page: int | None = None) -> int:
    chunk = Chunk(document_id=doc.id, kb_id=doc.kb_id, chunk_index=index, content=content, token_count=20,
                  page_start=page, page_end=page)
    db.add(chunk)
    db.flush()
    return chunk.id


@pytest.fixture
def manuals(db_session: Session, kb_products: UUID) -> dict[str, int]:
    """Three Products chunks: the TL-55 calibration page, the TL-55 care page and an HX-200 schedule."""
    tl55 = add_document(db_session, kb_products, "TL-55_torque_wrench_manual.pdf")
    hx200 = add_document(db_session, kb_products, "HX-200_respirator_manual.pdf")
    return {
        "calibration": add_chunk(db_session, tl55, 0, CALIBRATION, page=8),
        "care": add_chunk(db_session, tl55, 1, CARE, page=11),
        "hx_schedule": add_chunk(db_session, hx200, 0, HX_SCHEDULE, page=12),
    }


def test_finds_part_number_first(db_session: Session, kb_products: UUID, manuals: dict[str, int]) -> None:
    hits = keyword.search(db_session, "TL-55 calibration interval", kb_products, allowed_kb_ids=[kb_products])
    assert hits[0].chunk_id == manuals["calibration"]
    assert (hits[0].filename, hits[0].page_start) == ("TL-55_torque_wrench_manual.pdf", 8)
    assert 0 < hits[0].score < 1  # ts_rank_cd with flag 32 is scaled into 0..1


def test_any_mode_matches_natural_question(db_session: Session, kb_products: UUID, manuals: dict[str, int]) -> None:
    hits = keyword.search(db_session, "How often must the TL-55 be calibrated?", kb_products,
                          allowed_kb_ids=[kb_products], match="any")
    assert hits[0].chunk_id == manuals["calibration"]
    assert manuals["care"] in [h.chunk_id for h in hits]  # shares only "TL-55" with the question


def test_all_mode_requires_every_term(db_session: Session, kb_products: UUID, manuals: dict[str, int]) -> None:
    assert keyword.search(db_session, "How often must the TL-55 be calibrated?", kb_products,
                          allowed_kb_ids=[kb_products], match="all") == []
    hits = keyword.search(db_session, "TL-55 calibration", kb_products, allowed_kb_ids=[kb_products], match="all")
    assert [h.chunk_id for h in hits] == [manuals["calibration"]]


def test_stopword_only_query_returns_empty(db_session: Session, kb_products: UUID, manuals: dict[str, int]) -> None:
    assert keyword.search(db_session, "what is it", kb_products, allowed_kb_ids=[kb_products]) == []
    assert keyword.search(db_session, "what is it", kb_products, allowed_kb_ids=[kb_products], match="all") == []
    assert keyword.search(db_session, "?!", kb_products, allowed_kb_ids=[kb_products]) == []


def test_filters_by_kb_and_status(db_session: Session, kb_products: UUID, kb_general: UUID) -> None:
    wanted = add_chunk(db_session, add_document(db_session, kb_products, "TL-55_torque_wrench_manual.pdf"), 0,
                       CALIBRATION, page=8)
    add_chunk(db_session, add_document(db_session, kb_general, "warranty_and_returns_policy.pdf"), 0, CALIBRATION)
    add_chunk(db_session, add_document(db_session, kb_products, "old_manual.pdf", status="failed"), 0, CALIBRATION)
    hits = keyword.search(db_session, "TL-55 calibration interval", kb_products, allowed_kb_ids=[kb_products])
    assert [h.chunk_id for h in hits] == [wanted]


def test_sets_keyword_rank(db_session: Session, kb_products: UUID, manuals: dict[str, int]) -> None:
    hits = keyword.search(db_session, "TL-55 maintenance interval", kb_products, allowed_kb_ids=[kb_products], top_k=2)
    assert [h.keyword_rank for h in hits] == [1, 2]
    assert hits[0].score >= hits[1].score
    assert all(h.vector_rank is None and h.vector_score is None for h in hits)

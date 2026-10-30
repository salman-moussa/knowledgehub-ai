"""Ingestion pipeline against PostgreSQL (rolled back after each test). Needs `docker compose up -d db`."""

from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import REPO_ROOT
from app.models import Chunk, Document
from app.services.ingestion.pipeline import ingest_file

pytestmark = pytest.mark.db

CORPUS = REPO_ROOT / "data" / "corpus" / "meridian"


def chunk_rows(db: Session, document_id: UUID) -> int:
    return db.scalar(select(func.count()).select_from(Chunk).where(Chunk.document_id == document_id)) or 0


def test_trap_files_marked_failed(db_session: Session, kb_general: UUID) -> None:
    for filename, code in [("scanned_delivery_note.pdf", "no_text_layer"), ("corrupted_file.pdf", "parse_error")]:
        result = ingest_file(db_session, CORPUS / "_traps" / filename, kb_general)
        assert result.status == "failed", filename
        assert result.error is not None and result.error.startswith(f"{code}:"), result.error
        doc = db_session.get_one(Document, result.document_id)
        assert (doc.status, doc.error) == ("failed", result.error)
        assert chunk_rows(db_session, doc.id) == 0


def test_reingest_same_file_is_idempotent(db_session: Session, kb_general: UUID) -> None:
    path = CORPUS / "hr" / "remote_work_policy.txt"
    first = ingest_file(db_session, path, kb_general)
    assert first.status == "indexed" and first.chunk_count > 0
    second = ingest_file(db_session, path, kb_general)
    assert second.status == "unchanged"
    assert second.document_id == first.document_id
    assert second.chunk_count == first.chunk_count == chunk_rows(db_session, first.document_id)
    assert db_session.scalar(select(func.count()).select_from(Document).where(Document.kb_id == kb_general)) == 1

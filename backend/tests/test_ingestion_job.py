"""ingest_document_job() (Lab 09 step 5, written with Prompt F.1). Runs inside the test transaction (background_db),
embeds with the fake embedder and reads files from a temporary upload folder. No gateway call."""

import hashlib
from pathlib import Path

import pytest
from sqlalchemy import select

from app.models import Chunk, Document
from app.services.ingestion import jobs

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("upload_dir", "background_db")]

CORPUS = Path(__file__).resolve().parents[2] / "data" / "corpus" / "meridian"
NOTE = b"Dock 4 closes at 18:00 on Fridays.\n\nForklift keys are kept in the shift office."


@pytest.fixture
def stored_doc(db, kbs):
    """stored_doc(filename, data, status="pending") -> a document row plus its file in the upload folder."""

    def _make(filename: str = "dock_note.txt", data: bytes = NOTE, status: str = "pending") -> Document:
        mime = "application/pdf" if filename.endswith(".pdf") else "text/plain"
        doc = Document(kb_id=kbs["Operations"].id, filename=filename, mime_type=mime,
                       sha256=hashlib.sha256(data).hexdigest(), status=status)
        db.add(doc)
        db.flush()
        jobs.stored_path(doc).write_bytes(data)
        return doc

    return _make


def reload(db, doc: Document) -> Document:
    db.expire_all()
    return db.get_one(Document, doc.id)


def chunk_ids(db, doc: Document) -> set[int]:
    return set(db.scalars(select(Chunk.id).where(Chunk.document_id == doc.id)))


def test_job_ignores_document_that_is_no_longer_pending(db, stored_doc) -> None:
    # Deleted before the job started, already claimed by another job, or already indexed: the claim changes nothing.
    for status in ("deleted", "processing", "indexed"):
        doc = stored_doc(f"note_{status}.txt", NOTE + status.encode(), status=status)
        jobs.ingest_document_job(doc.id)
        assert reload(db, doc).status == status
        assert chunk_ids(db, doc) == set()


def test_job_sets_failed_on_extraction_error(db, stored_doc) -> None:
    scanned = (CORPUS / "_traps" / "scanned_delivery_note.pdf").read_bytes()
    doc = stored_doc("scanned_delivery_note.pdf", scanned)

    jobs.ingest_document_job(doc.id)

    row = reload(db, doc)
    assert row.status == "failed"
    assert row.error is not None and row.error.startswith("no_text_layer: ")
    assert chunk_ids(db, doc) == set()


def test_job_sets_failed_on_embedding_exception(db, stored_doc, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(texts: list[str]) -> list[list[float]]:
        raise RuntimeError("gateway said: key sk-secret-123 is invalid")

    monkeypatch.setattr(jobs, "embed_texts", broken)
    doc = stored_doc()

    jobs.ingest_document_job(doc.id)

    row = reload(db, doc)
    assert (row.status, row.error) == ("failed", "internal_error: see server logs")  # never the exception text
    assert chunk_ids(db, doc) == set()


def test_reindex_replaces_chunks_instead_of_adding(db, stored_doc) -> None:
    doc = stored_doc()
    jobs.ingest_document_job(doc.id)
    first = chunk_ids(db, doc)
    assert reload(db, doc).status == "indexed" and first

    reload(db, doc).status = "pending"  # what POST /reindex does
    db.flush()
    jobs.ingest_document_job(doc.id)

    second = chunk_ids(db, doc)
    assert reload(db, doc).status == "indexed"
    assert len(second) == len(first) and second.isdisjoint(first)

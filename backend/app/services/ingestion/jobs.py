"""Background ingestion of an uploaded document (Session 9, Lab 09 step 5, Prompt F.1).

The upload endpoint queues ingest_document_job(doc.id) with FastAPI BackgroundTasks after it has committed the
`pending` row. The job runs after the response, in the same process, so it opens its own database session.
Every path ends in `indexed` or `failed`; the startup sweep (fail_interrupted) covers a server restart.
"""

import logging
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import UUID

from sqlalchemy import CursorResult, delete, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import Chunk, Document
from app.services.embeddings import embed_texts
from app.services.ingestion import pipeline
from app.services.ingestion.extract import ExtractionError
from app.services.retrieval import vector

logger = logging.getLogger(__name__)

INTERRUPTED = "interrupted: server restarted; reindex to retry"


def stored_path(document: Document) -> Path:
    """Where the upload is kept: <upload_dir>/<document id><extension>. The client's filename is never a path."""
    return get_settings().upload_dir / f"{document.id}{Path(document.filename).suffix.lower()}"


def rowcount(result: Any) -> int:
    """Rows changed by an UPDATE or DELETE (0 means a conditional transition lost)."""
    return cast(CursorResult[Any], result).rowcount


def _fail(db: Session, document_id: UUID, error: str) -> None:
    db.execute(
        update(Document)
        .where(Document.id == document_id, Document.status == "processing")
        .values(status="failed", error=error)
    )
    db.commit()
    logger.warning("ingestion_failed", extra={"document_id": str(document_id), "status": "failed",
                                              "error_code": error.split(":", 1)[0]})


def ingest_document_job(document_id: UUID) -> None:
    start = time.perf_counter()
    with SessionLocal() as db:
        # Claim: only a pending document moves to processing. A deleted or already claimed one is left alone.
        claimed = rowcount(db.execute(
            update(Document)
            .where(Document.id == document_id, Document.status == "pending")
            .values(status="processing", error=None)
        ))
        db.commit()
        if claimed == 0:
            logger.info("ingestion_skipped", extra={"document_id": str(document_id)})
            return
        logger.info("ingestion_started", extra={"document_id": str(document_id), "status": "processing"})
        doc = db.get_one(Document, document_id)
        try:
            chunks = pipeline.build_chunks(
                stored_path(doc), doc.mime_type,
                base_metadata={"filename": doc.filename, "doc_version": doc.version, "sha256": doc.sha256},
            )
            vectors = embed_texts([c.content for c in chunks])
            # Replace, in one transaction: a failure keeps the old chunks, a success never duplicates them.
            db.execute(delete(Chunk).where(Chunk.document_id == doc.id))
            vector.store_chunks(db, doc, chunks, vectors)
            doc.status = "indexed"
            doc.indexed_at = datetime.now(UTC)
            doc.page_count = max((c.page_end or 0 for c in chunks), default=0) or None
            db.commit()
        except ExtractionError as exc:
            db.rollback()
            _fail(db, document_id, f"{exc.code}: {exc.message}")
            return
        except Exception:
            db.rollback()
            logger.exception("ingestion_error", extra={"document_id": str(document_id)})
            _fail(db, document_id, "internal_error: see server logs")  # never the exception text
            return
        logger.info("ingestion_indexed", extra={
            "document_id": str(document_id), "chunks": len(chunks), "page_count": doc.page_count,
            "latency_ms": int((time.perf_counter() - start) * 1000),
        })


def fail_interrupted() -> int:
    """Startup sweep: background tasks die with the process, so pending and processing rows can only be
    leftovers of a restart. Mark them failed so an editor can reindex them."""
    with SessionLocal() as db:
        swept = rowcount(db.execute(
            update(Document)
            .where(Document.status.in_(("pending", "processing")))
            .values(status="failed", error=INTERRUPTED)
        ))
        db.commit()
    if swept:
        logger.warning("ingestion_interrupted", extra={"documents": swept})
    return swept

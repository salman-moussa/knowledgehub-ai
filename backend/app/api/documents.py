"""Documents (Session 9): upload, delete and reindex (the lifecycle), plus the dev-only ingest route of Session 3.

Lifecycle (Lab 09 step 5, Prompt F.1):
    upload -> pending -> processing -> indexed
                                   \\-> failed
    indexed | failed --reindex--> pending
    pending | indexed | failed --delete--> deleted (chunks removed; row kept)
    delete or reindex while processing -> 409; anything on a deleted document -> 404

main.py includes `router` always and `dev_router` (POST /api/ingest) only when APP_ENV=development.
"""

import hashlib
import logging
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Response, UploadFile
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.config import REPO_ROOT, get_settings
from app.db import get_db
from app.models import Chunk, Document, KnowledgeBase, User
from app.schemas import DocumentOut, IngestRequest, IngestResponse
from app.services.ingestion import jobs
from app.services.ingestion.pipeline import ingest_file
from app.services.security import guards, rbac

logger = logging.getLogger(__name__)
router = APIRouter(tags=["documents"])
dev_router = APIRouter(tags=["documents"])

CORPUS_ROOT = REPO_ROOT / "data" / "corpus"
NOT_FOUND = {"code": "document_not_found", "message": "Document not found."}
BUSY = {"code": "document_busy", "message": "The document is being processed. Try again in a few seconds."}
editor_or_admin = rbac.require_role("editor", "admin")


def readable_document(document_id: UUID, db: Session, user: User) -> Document:
    """404 for a missing or deleted document and for one in a KB the user cannot read (never confirm it exists)."""
    doc = db.get(Document, document_id)
    if doc is None or doc.status == "deleted" or doc.kb_id not in rbac.allowed_kb_ids(user, db):
        raise HTTPException(404, detail=NOT_FOUND)
    return doc


@router.post("/kbs/{kb_id}/documents", status_code=202, response_model=DocumentOut)
def upload_document(
    kb_id: UUID,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(editor_or_admin),
) -> Document:
    settings = get_settings()
    if db.get(KnowledgeBase, kb_id) is None:
        raise HTTPException(404, detail={"code": "kb_not_found", "message": "knowledge base not found"})
    rbac.require_kb_access(kb_id, rbac.allowed_kb_ids(user, db))

    data = file.file.read(settings.max_upload_mb * 1024 * 1024 + 1)  # one byte more than allowed is enough to know
    try:
        checked = guards.validate_upload(file.filename or "", data, settings.max_upload_mb)
    except guards.UploadRejected as exc:
        raise HTTPException(exc.status, detail={"code": exc.code, "message": exc.message}) from None

    sha256 = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Document.id).where(
        Document.kb_id == kb_id, Document.sha256 == sha256, Document.status != "deleted"))
    if existing is not None:
        raise HTTPException(409, detail={"code": "duplicate", "message": "This file is already in the knowledge base.",
                                         "document_id": str(existing)})

    # Versioning (Session 9 homework, capstone): the same filename in the same KB is the next version of it.
    # The previous version stays searchable until the new one is indexed (retrieval keeps the newest indexed one).
    previous = db.scalars(select(Document).where(
        Document.kb_id == kb_id, Document.filename == checked.filename, Document.status != "deleted",
    ).order_by(Document.version.desc()).limit(1)).first()
    doc = Document(kb_id=kb_id, filename=checked.filename, mime_type=checked.mime_type, sha256=sha256,
                   version=previous.version + 1 if previous else 1, supersedes_id=previous.id if previous else None,
                   status="pending", uploaded_by=user.id)
    db.add(doc)
    db.flush()  # the id names the stored file
    path = jobs.stored_path(doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    try:
        db.commit()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    db.refresh(doc)
    logger.info("document_uploaded", extra={"document_id": str(doc.id), "kb_id": str(kb_id), "user_id": str(user.id),
                                            "status": doc.status, "bytes": len(data), "version": doc.version})
    background_tasks.add_task(jobs.ingest_document_job, doc.id)  # after the commit: the job must see the row
    return doc


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(
    document_id: UUID, db: Session = Depends(get_db), user: User = Depends(editor_or_admin)
) -> Response:
    doc = readable_document(document_id, db, user)
    changed = jobs.rowcount(db.execute(
        update(Document)
        .where(Document.id == document_id, Document.status.in_(("pending", "indexed", "failed")))
        .values(status="deleted")
    ))
    if changed == 0:  # processing (or changed by another request): the update touched nothing
        raise HTTPException(409, detail=BUSY)
    db.execute(delete(Chunk).where(Chunk.document_id == document_id))  # same transaction as the status change
    db.commit()
    jobs.stored_path(doc).unlink(missing_ok=True)  # after the commit: a file delete cannot be rolled back
    logger.info("document_deleted", extra={"document_id": str(document_id), "kb_id": str(doc.kb_id),
                                           "user_id": str(user.id), "status": "deleted"})
    return Response(status_code=204)


@router.post("/documents/{document_id}/reindex", status_code=202, response_model=DocumentOut)
def reindex_document(
    document_id: UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(editor_or_admin),
) -> Document:
    doc = readable_document(document_id, db, user)
    changed = jobs.rowcount(db.execute(
        update(Document)
        .where(Document.id == document_id, Document.status.in_(("indexed", "failed")))
        .values(status="pending", error=None)
    ))
    if changed == 0:  # processing (or changed by another request): the update touched nothing
        raise HTTPException(409, detail=BUSY)
    db.commit()
    db.refresh(doc)
    logger.info("document_reindex", extra={"document_id": str(document_id), "kb_id": str(doc.kb_id),
                                           "user_id": str(user.id), "status": "pending"})
    background_tasks.add_task(jobs.ingest_document_job, doc.id)
    return doc


@dev_router.post("/ingest", response_model=IngestResponse)
def ingest(req: IngestRequest, db: Session = Depends(get_db)) -> IngestResponse:
    """Ingest one file from data/corpus (path relative to the repository root). No embeddings."""
    path = (REPO_ROOT / req.path).resolve()
    if not path.is_relative_to(CORPUS_ROOT):
        raise HTTPException(400, detail={"code": "invalid_path", "message": "path must be inside data/corpus"})
    if not path.is_file():
        raise HTTPException(404, detail={"code": "file_not_found", "message": "file not found"})
    kb = db.scalar(select(KnowledgeBase).where(KnowledgeBase.name == req.kb_name))
    if kb is None:
        raise HTTPException(404, detail={"code": "kb_not_found", "message": "knowledge base not found"})
    result = ingest_file(db, path, kb.id)
    return IngestResponse(
        document_id=result.document_id,
        filename=path.name,
        status=result.status,
        chunk_count=result.chunk_count,
        error=result.error,
    )

"""Documents (Session 9): upload, delete and reindex (the lifecycle), plus the dev-only ingest route of Session 3.

Lifecycle (Lab 09 step 5, Prompt F.1):
    upload -> pending -> processing -> indexed
                                   \\-> failed
    indexed | failed --reindex--> pending
    pending | indexed | failed --delete--> deleted (chunks removed; row kept)
    delete or reindex while processing -> 409; anything on a deleted document -> 404

main.py includes `router` always and `dev_router` (POST /api/ingest) only when APP_ENV=development.
"""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import REPO_ROOT
from app.db import get_db
from app.models import KnowledgeBase, User
from app.schemas import IngestRequest, IngestResponse
from app.services.ingestion.pipeline import ingest_file
from app.services.security.auth import get_current_user

router = APIRouter(tags=["documents"])
dev_router = APIRouter(tags=["documents"])

CORPUS_ROOT = REPO_ROOT / "data" / "corpus"
NOT_IMPLEMENTED = {"code": "not_implemented", "message": "Lab 09 step 5"}


@router.post("/kbs/{kb_id}/documents", status_code=202)
def upload_document(
    kb_id: UUID,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    # TODO(lab-09): Prompt F.1 item 1 (require_role("editor", "admin"), KB access, validate_upload, duplicate 409,
    # insert pending row, write the file by document id, commit, then queue ingest_document_job; 202 DocumentOut)
    raise HTTPException(501, detail=NOT_IMPLEMENTED)


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> None:
    # TODO(lab-09): Prompt F.1 item 3
    raise HTTPException(501, detail=NOT_IMPLEMENTED)


@router.post("/documents/{document_id}/reindex", status_code=202)
def reindex_document(
    document_id: UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    # TODO(lab-09): Prompt F.1 item 4
    raise HTTPException(501, detail=NOT_IMPLEMENTED)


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

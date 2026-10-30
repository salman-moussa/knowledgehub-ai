"""Dev-only ingestion route. main.py includes this router only when APP_ENV=development."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import REPO_ROOT
from app.db import get_db
from app.models import KnowledgeBase
from app.schemas import IngestRequest, IngestResponse
from app.services.ingestion.pipeline import ingest_file

router = APIRouter(tags=["documents"])

CORPUS_ROOT = REPO_ROOT / "data" / "corpus"


@router.post("/ingest", response_model=IngestResponse)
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

"""Knowledge bases (Session 9): the list a user may choose from, and the documents of one knowledge base.

Capstone: admins create a knowledge base with POST /api/kbs (the acceptance tests' scratch KB, Document 7, 3.2).
"""

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Document, KnowledgeBase, User
from app.schemas import DocumentOut, KnowledgeBaseCreate, KnowledgeBaseOut
from app.services.security import rbac
from app.services.security.auth import get_current_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/kbs", tags=["knowledge bases"])


@router.get("", response_model=list[KnowledgeBaseOut])
def list_kbs(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[KnowledgeBase]:
    allowed = rbac.allowed_kb_ids(user, db)
    return list(db.scalars(select(KnowledgeBase).where(KnowledgeBase.id.in_(allowed)).order_by(KnowledgeBase.name)))


@router.post("", response_model=KnowledgeBaseOut, status_code=201)
def create_kb(
    body: KnowledgeBaseCreate, db: Session = Depends(get_db), admin: User = Depends(rbac.require_role("admin"))
) -> KnowledgeBase:
    """Admin only. 409 kb_exists when the name is taken (names are unique)."""
    if db.scalar(select(KnowledgeBase.id).where(KnowledgeBase.name == body.name)) is not None:
        raise HTTPException(409, detail={"code": "kb_exists", "message": "A knowledge base with this name exists."})
    kb = KnowledgeBase(**body.model_dump())
    db.add(kb)
    db.commit()
    db.refresh(kb)
    logger.info("kb_created", extra={"kb_id": str(kb.id), "user_id": str(admin.id)})
    return kb


@router.get("/{kb_id}/documents", response_model=list[DocumentOut])
def list_documents(
    kb_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[DocumentOut]:
    """Any user who may read the KB (403 otherwise); deleted documents are left out; newest first.
    is_latest is False for a version that a newer indexed version of the same file supersedes."""
    rbac.require_kb_access(kb_id, rbac.allowed_kb_ids(user, db))
    docs = list(db.scalars(
        select(Document)
        .where(Document.kb_id == kb_id, Document.status != "deleted")
        .order_by(Document.created_at.desc(), Document.filename)
    ))
    newest_indexed: dict[str, int] = {}
    for doc in docs:
        if doc.status == "indexed":
            newest_indexed[doc.filename] = max(doc.version, newest_indexed.get(doc.filename, 0))
    return [DocumentOut.model_validate(doc).model_copy(update={"is_latest": doc.version >= newest_indexed.get(
        doc.filename, 0)}) for doc in docs]

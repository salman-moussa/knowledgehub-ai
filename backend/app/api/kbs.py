"""Knowledge bases (Session 9): the list a user may choose from, and the documents of one knowledge base."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import KnowledgeBase, User
from app.schemas import KnowledgeBaseOut
from app.services.security import rbac
from app.services.security.auth import get_current_user

router = APIRouter(prefix="/kbs", tags=["knowledge bases"])


@router.get("", response_model=list[KnowledgeBaseOut])
def list_kbs(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[KnowledgeBase]:
    # TODO(lab-09): list only the knowledge bases whose id is in rbac.allowed_kb_ids(user, db)
    return list(db.scalars(select(KnowledgeBase).order_by(KnowledgeBase.name)))


@router.get("/{kb_id}/documents")
def list_documents(kb_id: UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> None:
    """Lab 09 step 5 (Prompt F.1): any user with access to the KB; no deleted documents; newest first."""
    # TODO(lab-09): 403 without KB access (rbac.require_kb_access), then return list[DocumentOut]
    raise HTTPException(501, detail={"code": "not_implemented", "message": "Lab 09 step 5"})


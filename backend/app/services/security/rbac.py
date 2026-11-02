"""Authorisation (Session 9): who may do what (require_role) and who may read which knowledge base.

Rule for reading a knowledge base: admins read every KB. Anyone else reads a KB when their role is in
allowed_roles OR their department is in allowed_departments. A missing department matches nothing.
"""

from collections.abc import Callable
from uuid import UUID

from fastapi import Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import User
from app.services.security.auth import get_current_user


def require_role(*roles: str) -> Callable[..., User]:
    """Provided. Dependency: the current user, or 403 when their role is not one of `roles`."""

    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "role_forbidden", "message": "Your role cannot perform this action."},
            )
        return user

    return checker


def allowed_kb_ids(user: User, db: Session) -> list[UUID]:
    """Ids of every knowledge base this user may read (see the rule above), ordered by name."""
    if user.role == "admin":
        rows = db.execute(text("SELECT id FROM knowledge_bases ORDER BY name"))
    else:
        rows = db.execute(
            text(
                """
                SELECT id FROM knowledge_bases
                WHERE CAST(:role AS text) = ANY(allowed_roles)
                   OR CAST(:department AS text) = ANY(allowed_departments)
                ORDER BY name
                """
            ),
            {"role": user.role, "department": user.department},
        )
    return [row.id for row in rows]


def require_kb_access(kb_id: UUID, allowed: list[UUID]) -> None:
    """Raise 403 with code "kb_forbidden" unless kb_id is in allowed."""
    if kb_id not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "kb_forbidden", "message": "You do not have access to this knowledge base."},
        )

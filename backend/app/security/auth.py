"""Who is calling? Development identity for Sessions 7 and 8.

get_current_user() reads the X-Dev-User header (an email of a seeded user) and loads that user.
Session 9 replaces the body of this function with JWT validation; the routes that depend on it do not change.
There is no password check here, so never expose this version outside a development machine.
"""

from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User

NOT_AUTHENTICATED = {"code": "not_authenticated", "message": "Not authenticated"}


def get_current_user(
    x_dev_user: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    """401 when the header is missing or names no seeded user."""
    email = (x_dev_user or "").strip().lower()
    if not email:
        raise HTTPException(status_code=401, detail=NOT_AUTHENTICATED)
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        raise HTTPException(status_code=401, detail=NOT_AUTHENTICATED)
    return user

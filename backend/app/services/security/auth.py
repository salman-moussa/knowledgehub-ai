"""Authentication (provided, Session 9): password hashing, JWT creation and the get_current_user() dependency.

Login follows the OAuth2 password flow of the FastAPI tutorial: POST /api/auth/login checks the password with
pwdlib (Argon2) and returns a JWT signed with JWT_SECRET (HS256). The token holds only the user id (`sub`) and its
times (`iat`, `exp`). Every protected route depends on get_current_user(), which verifies the signature and the
expiry and loads the user row, so the role and department used for authorisation always come from the database.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User

ALGORITHM = "HS256"
# auto_error=False: a missing header gets our own error body instead of FastAPI's plain {"detail": "..."}
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)
password_hash = PasswordHash.recommended()
# Verified when the email is unknown, so a wrong email takes as long as a wrong password.
DUMMY_HASH = password_hash.hash("not-a-real-password")

NOT_AUTHENTICATED = {"code": "not_authenticated", "message": "Not authenticated"}
INVALID_TOKEN = {"code": "invalid_token", "message": "Could not validate credentials."}


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return password_hash.verify(password, hashed)


def authenticate(db: Session, email: str, password: str) -> User | None:
    """The user with this email and password, or None. Emails are compared in lower case."""
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        verify_password(password, DUMMY_HASH)
        return None
    return user if verify_password(password, user.password_hash) else None


def create_access_token(user_id: UUID, expires_minutes: int | None = None) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    minutes = settings.jwt_expire_minutes if expires_minutes is None else expires_minutes
    payload = {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=minutes)}
    return jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def get_current_user(token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    """401 unless the request carries a valid, unexpired token of an existing user."""
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=NOT_AUTHENTICATED,
                            headers={"WWW-Authenticate": "Bearer"})
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=INVALID_TOKEN,
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        # algorithms is pinned: a token that declares "none" or another algorithm is rejected
        payload = jwt.decode(token, get_settings().jwt_secret.get_secret_value(), algorithms=[ALGORITHM])
        user_id = UUID(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError, TypeError):
        raise credentials_error from None
    user = db.get(User, user_id)
    if user is None:
        raise credentials_error
    return user


def get_optional_user(token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User | None:
    """None without a token; otherwise the same checks as get_current_user() (a bad token is still 401)."""
    return get_current_user(token, db) if token else None

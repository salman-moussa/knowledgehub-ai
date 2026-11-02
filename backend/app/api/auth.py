"""Login and the current user (provided, Session 9). OAuth2 password flow: a form with username and password."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.schemas import TokenOut, UserOut
from app.services.security.auth import authenticate, create_access_token, get_current_user

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: Session = Depends(get_db)) -> TokenOut:
    """`username` is the email address. The same 401 for an unknown email and a wrong password."""
    user = authenticate(db, form.username, form.password)
    if user is None:
        logger.info("login_failed")  # never the email or the password
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_credentials", "message": "Incorrect email or password."},
            headers={"WWW-Authenticate": "Bearer"},
        )
    logger.info("login", extra={"user_id": str(user.id)})
    return TokenOut(access_token=create_access_token(user.id), token_type="bearer")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user

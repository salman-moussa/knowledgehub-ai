from __future__ import annotations

import logging
import os
from collections.abc import Callable

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from openai import OpenAI
from sqlalchemy import text

from app import __version__
from app.config import get_settings, settings
from app.db import engine

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])
Check = Callable[[], bool]


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness: the process is up. It does not check the database or the gateway."""
    return {"status": "ok", "env": get_settings().app_env, "version": __version__}


def check_db() -> bool:
    # TODO(lab-11): open a connection from engine, execute text("SELECT 1"), return True.
    # On any exception: log a warning with the exception TYPE only, return False.
    raise NotImplementedError("TODO(lab-11): check_db")


def check_gateway() -> bool:
    # TODO(lab-11): create an OpenAI client with base_url=settings.llm_base_url,
    # api_key=settings.llm_api_key.get_secret_value(), timeout=2.0, max_retries=0; call client.models.list().
    # This costs no tokens. On any exception: log the exception TYPE only, return False.
    raise NotImplementedError("TODO(lab-11): check_gateway")


def get_readiness_checks() -> dict[str, Check]:
    return {"db": check_db, "gateway": check_gateway}


@router.get("/health/ready")
def ready(checks: dict[str, Check] = Depends(get_readiness_checks)) -> JSONResponse:
    """Readiness: can the service do its job? For people, monitors and the smoke test, not for Docker."""
    # TODO(lab-11): run each check -> "ok" or "fail".
    # Body: {"status": "ready" | "not_ready", "version": APP_VERSION env or "dev", "checks": {...}}
    # Status code: 200 when every check is ok, otherwise 503.
    raise NotImplementedError("TODO(lab-11): ready")

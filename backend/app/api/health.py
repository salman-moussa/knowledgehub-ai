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
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:  # readiness turns every failure into "fail"; the message could hold the database URL
        logger.warning("readiness: database check failed (%s)", type(exc).__name__)
        return False


def check_gateway() -> bool:
    try:
        client = OpenAI(base_url=settings.llm_base_url, api_key=settings.llm_api_key.get_secret_value(),
                        timeout=2.0, max_retries=0)
        client.models.list()  # costs no tokens
        return True
    except Exception as exc:  # an authentication error can echo part of the key: log the type only
        logger.warning("readiness: gateway check failed (%s)", type(exc).__name__)
        return False


def get_readiness_checks() -> dict[str, Check]:
    return {"db": check_db, "gateway": check_gateway}


@router.get("/health/ready")
def ready(checks: dict[str, Check] = Depends(get_readiness_checks)) -> JSONResponse:
    """Readiness: can the service do its job? For people, monitors and the smoke test, not for Docker."""
    results = {name: ("ok" if check() else "fail") for name, check in checks.items()}
    is_ready = all(value == "ok" for value in results.values())
    body = {
        "status": "ready" if is_ready else "not_ready",
        # the image tag of the running release (deploy/.env); read per request so a test can set it
        "version": os.environ.get("APP_VERSION", "dev"),
        "checks": results,
    }
    return JSONResponse(body, status_code=200 if is_ready else 503)

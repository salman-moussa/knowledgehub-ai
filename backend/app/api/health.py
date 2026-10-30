from fastapi import APIRouter

from app import __version__
from app.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness: the process is up. It does not check the database or the gateway."""
    return {"status": "ok", "env": get_settings().app_env, "version": __version__}

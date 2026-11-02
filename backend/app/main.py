import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.api import auth, chat, conversations, documents, health, kbs, rag, search
from app.config import get_settings
from app.logging_setup import RequestLogMiddleware, setup_logging
from app.services.ingestion import jobs

settings = get_settings()
setup_logging(settings.log_level)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Startup (Session 9): create the upload folder and fail the documents a restart interrupted."""
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    try:
        jobs.fail_interrupted()
    except SQLAlchemyError:
        logger.warning("startup_sweep_skipped", extra={"reason": "database unavailable"})
    yield


app = FastAPI(title="KnowledgeHub AI", version=__version__, lifespan=lifespan)
app.add_middleware(RequestLogMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(chat.router, prefix="/api")
app.include_router(search.router, prefix="/api")
app.include_router(rag.router, prefix="/api")
app.include_router(conversations.router, prefix="/api")
app.include_router(kbs.router, prefix="/api")
app.include_router(documents.router, prefix="/api")
if settings.app_env == "development":
    app.include_router(documents.dev_router, prefix="/api")  # dev-only POST /api/ingest

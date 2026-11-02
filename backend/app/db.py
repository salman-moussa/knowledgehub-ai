from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

# Creating the engine does not connect; the first query does.
engine = create_engine(get_settings().database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

# The tools (Session 8) read live data through this engine only: role kh_readonly may SELECT from schema inventory
# and nothing else. Every session is also read-only, and a query is cancelled after 2 seconds.
READONLY_CONNECT_ARGS = {"options": "-c statement_timeout=2000 -c default_transaction_read_only=on"}
readonly_engine = create_engine(
    get_settings().readonly_database_url, pool_pre_ping=True, connect_args=READONLY_CONNECT_ARGS
)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, closed afterwards."""
    with SessionLocal() as session:
        yield session

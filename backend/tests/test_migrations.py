"""Migration 0004_pgvector is reversible (downgrade then upgrade on the test database)."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect

pytestmark = pytest.mark.db

ALEMBIC_DIR = Path(__file__).resolve().parents[1] / "alembic"


def chunk_schema(engine: Engine) -> tuple[dict[str, str], set[str]]:
    insp = inspect(engine)
    columns = {c["name"]: str(c["type"]) for c in insp.get_columns("chunks")}
    return columns, {i["name"] for i in insp.get_indexes("chunks")}


def test_pgvector_migration_round_trip(db_engine: Engine) -> None:
    cfg = Config()
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))
    with db_engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0003_documents_chunks")
    columns, indexes = chunk_schema(db_engine)
    assert "embedding" not in columns and "tsv" not in columns
    assert {"chunks_embedding_hnsw_idx", "chunks_tsv_gin_idx"}.isdisjoint(indexes)

    with db_engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    columns, indexes = chunk_schema(db_engine)
    assert columns["embedding"] == "VECTOR(768)"
    assert columns["tsv"] == "TSVECTOR"
    assert {"chunks_embedding_hnsw_idx", "chunks_tsv_gin_idx"} <= indexes

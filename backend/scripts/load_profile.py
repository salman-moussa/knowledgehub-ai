"""Load one chunk profile (c300, c600 or c900) into the database for the Lab 06 experiments.

From backend/:  uv run python scripts/load_profile.py c600

A profile is the whole corpus chunked at one size, with one vector per chunk: data/cache/profiles/<name>.parquet
(built by scripts/build_embeddings_cache.py --profile). Loading REPLACES every document and chunk in the database
(APP_ENV=development only) and restarts the chunk ids at 1. Every chunk gets "chunk_profile" in its metadata, which
the eval runner checks: SELECT DISTINCT metadata->>'chunk_profile' FROM chunks.
"""

import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so `app` imports when run as a script

import pyarrow.parquet as pq  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from app.config import REPO_ROOT, get_settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Chunk, Document, KnowledgeBase  # noqa: E402

PROFILES_DIR = REPO_ROOT / "data" / "cache" / "profiles"


def main() -> int:
    parser = argparse.ArgumentParser(description="Replace all chunks with one chunk profile from data/cache/profiles/.")
    parser.add_argument("profile", choices=["c300", "c600", "c900"])
    args = parser.parse_args()
    settings = get_settings()
    start = time.perf_counter()

    path = PROFILES_DIR / f"{args.profile}.parquet"
    meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    if meta.get("synthetic"):
        print(f"WARNING: {meta['note']}")
    if meta["embedding_alias"] != settings.embedding_model:
        alias = meta["embedding_alias"]
        print(f"Refused: EMBEDDING_MODEL mismatch (profile {alias}, settings {settings.embedding_model})")
        return 1
    rows = pq.read_table(path).to_pylist()
    bad = next((len(r["embedding"]) for r in rows if len(r["embedding"]) != settings.embedding_dim), None)
    if meta["dim"] != settings.embedding_dim or bad is not None:
        print(f"Refused: dimension mismatch {bad or meta['dim']} != {settings.embedding_dim}")
        return 1
    if settings.app_env != "development":
        print(f"Refused: loading a profile deletes all documents; APP_ENV must be development (is {settings.app_env})")
        return 1

    documents: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        documents[(r["kb"], r["sha256"])].append(r)

    with SessionLocal() as db:
        kb_ids = {kb.name: kb.id for kb in db.scalars(select(KnowledgeBase))}
        missing = sorted({kb for kb, _ in documents} - kb_ids.keys())
        if missing:
            print(f"Refused: unknown knowledge bases {missing}; run `uv run alembic upgrade head`")
            return 1
        db.execute(text("DELETE FROM chunks"))
        db.execute(text("DELETE FROM documents"))
        db.execute(text("SELECT setval(pg_get_serial_sequence('chunks', 'id'), 1, false)"))
        for (kb_name, sha256), chunks in documents.items():
            first = chunks[0]
            doc = Document(kb_id=kb_ids[kb_name], filename=first["filename"], mime_type=first["mime_type"],
                           sha256=sha256, version=1, status="indexed", page_count=first["page_count"],
                           indexed_at=datetime.now(UTC))
            db.add(doc)
            db.flush()
            db.add_all(
                Chunk(document_id=doc.id, kb_id=doc.kb_id, chunk_index=c["chunk_index"], content=c["content"],
                      token_count=c["token_count"], page_start=c["page_start"], page_end=c["page_end"],
                      section=c["section"], meta=json.loads(c["metadata"]) | {"chunk_profile": args.profile},
                      embedding=c["embedding"])
                for c in chunks
            )
        db.commit()

    print(f"Loaded profile {args.profile}: {len(documents)} documents, {len(rows)} chunks, "
          f"{settings.embedding_dim}-dim vectors ({time.perf_counter() - start:.1f} s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

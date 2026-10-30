"""Load the shared embeddings cache (reference chunks + vectors for the whole corpus) into the database.

From backend/:  uv run python scripts/load_embeddings_cache.py [PATH] [--reset]

PATH defaults to ../data/cache/embeddings_768.parquet; its metadata is the .meta.json file next to it.
The loader refuses when EMBEDDING_MODEL or EMBEDDING_DIM differ from the metadata: cached vectors are only
valid for the model and dimension that built them. --reset deletes every document and chunk first and
restarts the chunk ids at 1 (APP_ENV=development only). Without --reset, documents already loaded
(same KB and file hash) are skipped.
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
from sqlalchemy import func, select, text  # noqa: E402

from app.config import REPO_ROOT, get_settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Chunk, Document, KnowledgeBase  # noqa: E402

DEFAULT_PATH = REPO_ROOT / "data" / "cache" / "embeddings_768.parquet"


def refuse(reason: str) -> int:
    print(f"Loader refused: {reason}")
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Load data/cache/embeddings_768.parquet into PostgreSQL.")
    parser.add_argument("path", nargs="?", type=Path, default=DEFAULT_PATH)
    parser.add_argument("--reset", action="store_true", help="delete all documents and chunks first (development)")
    args = parser.parse_args()
    settings = get_settings()
    start = time.perf_counter()

    meta = json.loads(args.path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    print(f"Cache metadata: alias={meta['embedding_alias']}  dim={meta['dim']}  chunker={meta['chunker']}")
    if meta.get("synthetic"):
        print(f"WARNING: {meta['note']}")
    if meta["embedding_alias"] != settings.embedding_model:
        alias = meta["embedding_alias"]
        return refuse(f"EMBEDDING_MODEL mismatch (cache {alias}, settings {settings.embedding_model})")
    if meta["dim"] != settings.embedding_dim:
        return refuse(f"EMBEDDING_DIM mismatch (cache {meta['dim']}, settings {settings.embedding_dim})")
    print(f"Settings:       EMBEDDING_MODEL={settings.embedding_model}  EMBEDDING_DIM={settings.embedding_dim}  OK")

    rows = pq.read_table(args.path).to_pylist()
    if len(rows) != meta["chunks"]:
        return refuse(f"the file has {len(rows)} chunks, the metadata says {meta['chunks']}")
    if any(len(r["embedding"]) != meta["dim"] for r in rows):
        return refuse(f"a vector does not have {meta['dim']} dimensions")
    documents: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        documents[(r["kb"], r["sha256"])].append(r)

    with SessionLocal() as db:
        if args.reset:
            if settings.app_env != "development":
                return refuse(f"--reset only runs with APP_ENV=development (APP_ENV={settings.app_env})")
            n_docs = db.scalar(select(func.count()).select_from(Document))
            n_chunks = db.scalar(select(func.count()).select_from(Chunk))
            db.execute(text("DELETE FROM chunks"))
            db.execute(text("DELETE FROM documents"))
            # chunk ids start at 1 again, so every pair gets the same ids for the same chunks
            db.execute(text("SELECT setval(pg_get_serial_sequence('chunks', 'id'), 1, false)"))
            print(f"--reset: deleted {n_docs} documents and {n_chunks} chunks (APP_ENV={settings.app_env})")

        kb_ids = {kb.name: kb.id for kb in db.scalars(select(KnowledgeBase))}
        missing = sorted({kb for kb, _ in documents} - kb_ids.keys())
        if missing:
            return refuse(f"unknown knowledge bases {missing}; run `uv run alembic upgrade head`")

        loaded_docs = loaded_chunks = skipped = 0
        for (kb_name, sha256), chunks in documents.items():
            kb_id = kb_ids[kb_name]
            exists = db.scalar(
                select(Document.id).where(Document.kb_id == kb_id, Document.sha256 == sha256,
                                          Document.status != "deleted")
            )
            if exists is not None:
                skipped += 1
                continue
            first = chunks[0]
            doc = Document(kb_id=kb_id, filename=first["filename"], mime_type=first["mime_type"], sha256=sha256,
                           version=1, status="indexed", page_count=first["page_count"],
                           indexed_at=datetime.now(UTC))
            db.add(doc)
            db.flush()
            db.add_all(
                Chunk(document_id=doc.id, kb_id=kb_id, chunk_index=c["chunk_index"], content=c["content"],
                      token_count=c["token_count"], page_start=c["page_start"], page_end=c["page_end"],
                      section=c["section"], meta=json.loads(c["metadata"]), embedding=c["embedding"])
                for c in chunks
            )
            loaded_docs += 1
            loaded_chunks += len(chunks)
        db.commit()

    n_kbs = len({kb for kb, _ in documents})
    print(f"Loaded {loaded_docs} documents and {loaded_chunks} chunks into {n_kbs} knowledge bases "
          f"in {time.perf_counter() - start:.1f} s" + (f" ({skipped} already loaded, skipped)" if skipped else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

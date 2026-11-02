"""Instructor tool: embed the evaluation questions once, so evaluation runs need no gateway call (Session 06).

From backend/, with LLM_BASE_URL, LLM_API_KEY and EMBEDDING_MODEL pointing at the course gateway:
    uv run python ../eval/embed_questions.py --source-model "<model id behind course-embed>"

Reads every question of --dataset (all splits in the file) and writes --out plus a .meta.json next to it.
Re-run it whenever course-embed is remapped, together with the chunk profiles: question and chunk vectors
must come from the same model. --synthetic marks an offline stand-in (vectors from app.dev_fake).
"""

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))  # so `app` imports when run from backend/ with uv

import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.services.embeddings import embed_texts  # noqa: E402

SCHEMA = pa.schema([("id", pa.string()), ("question", pa.string()), ("embedding", pa.list_(pa.float32()))])


def main() -> int:
    parser = argparse.ArgumentParser(description="Embed evaluation questions into a parquet query cache.")
    parser.add_argument("--dataset", type=Path, default=REPO_ROOT / "data" / "eval" / "retrieval_eval.jsonl")
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "data" / "cache" / "eval_queries_768.parquet")
    parser.add_argument("--source-model", required=True, help="model id the gateway alias maps to (for meta.json)")
    parser.add_argument("--synthetic", action="store_true", help="mark the cache as an offline stand-in")
    args = parser.parse_args()
    settings = get_settings()

    rows = [json.loads(line) for line in args.dataset.read_text(encoding="utf-8").splitlines() if line.strip()]
    vectors = embed_texts([r["question"] for r in rows])
    table = [{"id": r["id"], "question": r["question"], "embedding": v} for r, v in zip(rows, vectors, strict=True)]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(table, schema=SCHEMA), args.out, compression="zstd")
    meta = {"embedding_alias": settings.embedding_model, "source_model": args.source_model,
            "dim": settings.embedding_dim, "dataset": args.dataset.name, "questions": len(rows),
            "synthetic": args.synthetic}
    if args.synthetic:
        meta["note"] = "Synthetic stand-in: hashed vectors from app.dev_fake, not from course-embed."
    args.out.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {len(rows)} question vectors to {args.out.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Instructor tool: chunk the whole corpus with the reference chunker and embed it into the shared cache.

From backend/, with LLM_BASE_URL, LLM_API_KEY and EMBEDDING_MODEL pointing at the course gateway:
    uv run python scripts/build_embeddings_cache.py --source-model "<model id behind course-embed>"

Writes data/cache/embeddings_768.parquet and embeddings_768.meta.json. No database is needed.
Run it on session-04-solution: embed_texts is still a lab TODO on the starter.
--synthetic marks the cache as an offline stand-in (vectors from app.dev_fake, not from course-embed).
"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so `app` imports when run as a script

import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

from app.config import REPO_ROOT, get_settings  # noqa: E402
from app.models import Document, KnowledgeBase  # noqa: E402
from app.services.embeddings import embed_texts  # noqa: E402
from app.services.ingestion.chunk import DEFAULT_MAX_TOKENS, DEFAULT_OVERLAP_TOKENS, chunk_blocks  # noqa: E402
from app.services.ingestion.clean import clean_blocks  # noqa: E402
from app.services.ingestion.extract import SUPPORTED_TYPES, ExtractionError, extract  # noqa: E402
from app.services.ingestion.pipeline import _base_metadata, file_sha256  # noqa: E402

CORPUS = REPO_ROOT / "data" / "corpus" / "meridian"
DEFAULT_OUT = REPO_ROOT / "data" / "cache" / "embeddings_768.parquet"
KB_BY_FOLDER = {"hr": "General", "sales": "General", "products": "Products", "operations": "Operations",
                "it": "IT-Restricted"}  # same mapping as data/README.md; _traps/ is never bulk-loaded

SCHEMA = pa.schema([
    ("kb", pa.string()), ("folder", pa.string()), ("filename", pa.string()), ("mime_type", pa.string()),
    ("sha256", pa.string()), ("page_count", pa.int32()), ("chunk_index", pa.int32()), ("content", pa.string()),
    ("token_count", pa.int32()), ("page_start", pa.int32()), ("page_end", pa.int32()), ("section", pa.string()),
    ("metadata", pa.string()), ("embedding", pa.list_(pa.float32())),
])


def collect_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for folder, kb_name in KB_BY_FOLDER.items():
        for path in sorted((CORPUS / folder).iterdir()):
            if path.suffix.lower() not in SUPPORTED_TYPES:
                continue
            sha256 = file_sha256(path)
            try:
                extracted = extract(path)
            except ExtractionError as exc:
                print(f"skipped {folder}/{path.name}: {exc.code}")
                continue
            doc = Document(version=1, sha256=sha256)
            chunks = chunk_blocks(clean_blocks(extracted.blocks), max_tokens=DEFAULT_MAX_TOKENS,
                                  overlap_tokens=DEFAULT_OVERLAP_TOKENS,
                                  base_metadata=_base_metadata(path, KnowledgeBase(name=kb_name), doc))
            for c in chunks:
                rows.append({
                    "kb": kb_name, "folder": folder, "filename": path.name,
                    "mime_type": SUPPORTED_TYPES[path.suffix.lower()], "sha256": sha256,
                    "page_count": extracted.page_count, "chunk_index": c.chunk_index, "content": c.content,
                    "token_count": c.token_count, "page_start": c.page_start, "page_end": c.page_end,
                    "section": c.section, "metadata": json.dumps(c.metadata, sort_keys=True),
                })
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the shared embeddings cache.")
    parser.add_argument("--source-model", required=True, help="model id the gateway alias maps to (for meta.json)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--synthetic", action="store_true", help="mark the cache as an offline stand-in")
    args = parser.parse_args()
    settings = get_settings()

    start = time.perf_counter()
    rows = collect_rows()
    vectors = embed_texts([str(r["content"]) for r in rows])
    for row, vec in zip(rows, vectors, strict=True):
        row["embedding"] = vec

    args.out.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), args.out, compression="zstd")
    meta = {
        "embedding_alias": settings.embedding_model,
        "source_model": args.source_model,
        "dim": settings.embedding_dim,
        "chunker": f"reference-s03 ({DEFAULT_MAX_TOKENS}/{DEFAULT_OVERLAP_TOKENS})",
        "documents": len({(r["kb"], r["sha256"]) for r in rows}),
        "chunks": len(rows),
        "knowledge_bases": sorted({str(r["kb"]) for r in rows}),
        "synthetic": args.synthetic,
    }
    if args.synthetic:
        meta["note"] = ("Synthetic stand-in: hashed vectors from app.dev_fake, not from course-embed. "
                        "Rebuild with the real gateway before class.")
    meta_path = args.out.with_suffix(".meta.json")
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {meta['documents']} documents and {meta['chunks']} chunks to {args.out.name} "
          f"in {time.perf_counter() - start:.1f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

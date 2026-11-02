"""Ingestion pipeline (provided): hash, status, extract -> clean -> chunk -> store [-> embed].

Command line, from backend/:
    uv run python -m app.services.ingestion.pipeline FILE [FILE ...] --kb General [--force] [--embed]
        [--max-tokens 600] [--overlap 90]
"""
from __future__ import annotations

import argparse
import hashlib
import logging
import math
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.config import REPO_ROOT
from app.logging_setup import setup_logging
from app.models import Chunk as ChunkRow
from app.models import Document, KnowledgeBase
from app.services.embeddings import DEFAULT_BATCH_SIZE, EmbeddingError, embed_texts, to_pgvector
from app.services.ingestion.chunk import DEFAULT_MAX_TOKENS, DEFAULT_OVERLAP_TOKENS, Chunk, chunk_blocks
from app.services.ingestion.clean import clean_blocks
from app.services.ingestion.extract import SUPPORTED_TYPES, ExtractionError, extract
from app.services.retrieval.vector import Embedder

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IngestResult:
    document_id: UUID
    status: str  # "indexed", "failed" or "unchanged"
    chunk_count: int
    error: str | None = None
    embedded: int = 0  # chunks that got a vector in this run (--embed)
    embed_seconds: float = 0.0


def file_sha256(path: Path) -> str:
    """Hash the file bytes in streamed blocks; the whole file is never in memory."""
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _source_path(path: Path) -> str:
    resolved = path.resolve()
    return resolved.relative_to(REPO_ROOT).as_posix() if resolved.is_relative_to(REPO_ROOT) else path.name


def _base_metadata(path: Path, kb: KnowledgeBase, doc: Document) -> dict[str, Any]:
    """Copied into every chunk's metadata."""
    return {
        "source_path": _source_path(path),
        "folder": path.parent.name,
        "filename": path.name,
        "kb": kb.name,
        "doc_version": doc.version,
        "sha256": doc.sha256,
    }


def _count_chunks(db: Session, document_id: UUID) -> int:
    return db.scalar(select(func.count()).select_from(ChunkRow).where(ChunkRow.document_id == document_id)) or 0


def _fail(db: Session, doc: Document, error: str) -> IngestResult:
    db.execute(delete(ChunkRow).where(ChunkRow.document_id == doc.id))
    doc.status = "failed"
    doc.error = error
    db.commit()
    logger.warning("ingestion_failed", extra={"document_id": str(doc.id), "error_code": error.split(":", 1)[0]})
    return IngestResult(doc.id, "failed", 0, error)


def build_chunks(path: Path, mime_type: str, *, base_metadata: dict[str, Any] | None = None) -> list[Chunk]:
    """Provided (Session 9): extract, clean and chunk one stored file. Nothing is written to the database.

    Raises ExtractionError (code no_text_layer, parse_error, empty, ...) when the file gives no usable text.
    """
    expected = SUPPORTED_TYPES.get(path.suffix.lower())
    if expected is None or expected != mime_type:
        raise ExtractionError("unsupported_type", f"Cannot process {mime_type} stored as {path.suffix}.")
    extracted = extract(path)
    chunks = chunk_blocks(clean_blocks(extracted.blocks), base_metadata=base_metadata)
    if not chunks:
        raise ExtractionError("empty", "No text left after cleaning.")
    return chunks


def embed_document_chunks(db: Session, document_id: UUID, *,
                          embed: Embedder = embed_texts) -> int:
    rows = db.execute(
        text("SELECT id, content FROM chunks "
             "WHERE document_id = :doc AND embedding IS NULL ORDER BY chunk_index"),
        {"doc": document_id},
    ).all()
    if not rows:
        return 0
    vectors = embed([r.content for r in rows])
    db.execute(
        text("UPDATE chunks SET embedding = CAST(:emb AS vector) WHERE id = :id"),
        [{"id": r.id, "emb": to_pgvector(v)} for r, v in zip(rows, vectors, strict=True)],
    )
    return len(rows)


def ingest_file(
    db: Session,
    path: Path,
    kb_id: UUID,
    *,
    force: bool = False,
    embed: bool = False,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,
) -> IngestResult:
    """Ingest one file into one knowledge base. Same bytes already indexed in that KB: "unchanged".

    embed=True stores a vector for every chunk that has none, before the document becomes "indexed"."""
    kb = db.get_one(KnowledgeBase, kb_id)
    sha256 = file_sha256(path)
    doc = db.scalars(
        select(Document)
        .where(Document.kb_id == kb_id, Document.sha256 == sha256, Document.status != "deleted")
        .order_by(Document.created_at.desc())
    ).first()
    if doc is not None and doc.status == "indexed" and not force:
        embedded, seconds = 0, 0.0
        if embed:  # fill vectors that are still missing, for example after a Lab 3 run without --embed
            embedded, seconds = _embed_step(db, doc.id)
            db.commit()
        return IngestResult(doc.id, "unchanged", _count_chunks(db, doc.id), embedded=embedded, embed_seconds=seconds)
    if doc is None:  # first time we see these bytes in this KB; a failed or forced document is reprocessed
        doc = Document(
            kb_id=kb_id,
            filename=path.name,
            mime_type=SUPPORTED_TYPES.get(path.suffix.lower(), "application/octet-stream"),
            sha256=sha256,
            version=1,
        )
        db.add(doc)
    doc.status = "processing"
    doc.error = None
    db.commit()

    try:
        extracted = extract(path)
        blocks = clean_blocks(extracted.blocks)
        chunks = chunk_blocks(
            blocks,
            max_tokens=max_tokens,
            overlap_tokens=overlap_tokens,
            base_metadata=_base_metadata(path, kb, doc),
        )
        if not chunks:
            raise ExtractionError("empty", "No text left after cleaning.")
    except ExtractionError as exc:
        return _fail(db, doc, f"{exc.code}: {exc.message}")
    except Exception:
        logger.exception("ingestion crashed", extra={"document_id": str(doc.id)})
        return _fail(db, doc, "internal_error: unexpected failure, see server logs")

    # Delete before insert: re-ingesting (with force) replaces the chunks instead of duplicating them.
    db.execute(delete(ChunkRow).where(ChunkRow.document_id == doc.id))
    db.add_all(
        ChunkRow(
            document_id=doc.id,
            kb_id=kb_id,
            chunk_index=c.chunk_index,
            content=c.content,
            token_count=c.token_count,
            page_start=c.page_start,
            page_end=c.page_end,
            section=c.section,
            meta=c.metadata,
        )
        for c in chunks
    )
    embedded, seconds = 0, 0.0
    if embed:
        db.flush()  # the chunk rows must exist before embed_document_chunks reads them
        try:
            embedded, seconds = _embed_step(db, doc.id)
        except EmbeddingError as exc:
            return _fail(db, doc, f"embedding_failed: {exc}")
    doc.status = "indexed"
    doc.page_count = extracted.page_count
    doc.indexed_at = datetime.now(UTC)
    db.commit()
    return IngestResult(doc.id, "indexed", len(chunks), embedded=embedded, embed_seconds=seconds)


def _embed_step(db: Session, document_id: UUID) -> tuple[int, float]:
    start = time.perf_counter()
    embedded = embed_document_chunks(db, document_id)
    return embedded, time.perf_counter() - start


def _report_line(path: Path, kb_name: str, result: IngestResult, page_count: int | None, embed: bool = False) -> str:
    if result.status == "failed":
        return f"{'[failed]':<9}{path.name:<34}{'kb=' + kb_name:<15}error={result.error}"
    pages = str(page_count) if page_count is not None else "-"
    embedded = ""
    if embed:
        batches = math.ceil(result.embedded / DEFAULT_BATCH_SIZE)
        embedded = (
            f"embedded={result.embedded} ({batches} batch{'' if batches == 1 else 'es'}, "
            f"{result.embed_seconds:.1f} s)  "
        )
    return (
        f"{'[ok]':<9}{path.name:<34}{'kb=' + kb_name:<15}{'pages=' + pages:<10}"
        f"{'chunks=' + str(result.chunk_count):<11}{embedded}status={result.status}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest files into a knowledge base.")
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--kb", required=True, help="knowledge base name, for example General")
    parser.add_argument("--force", action="store_true", help="re-chunk even if the same bytes are indexed")
    parser.add_argument("--embed", action="store_true", help="store a vector for every chunk (calls the gateway)")
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    parser.add_argument("--overlap", type=int, default=DEFAULT_OVERLAP_TOKENS)
    args = parser.parse_args(argv)
    if not 0 <= args.overlap <= args.max_tokens // 2:
        parser.error("overlap_tokens must be between 0 and max_tokens // 2")
    setup_logging("ERROR")  # keep the report readable; crashes are still logged

    from app.db import SessionLocal  # imported here so --help works without a database

    exit_code = 0
    with SessionLocal() as db:
        kb = db.scalar(select(KnowledgeBase).where(KnowledgeBase.name == args.kb))
        if kb is None:
            parser.error(f"unknown knowledge base {args.kb!r}")
        for path in args.files:
            if not path.is_file():
                print(f"{'[failed]':<9}{path.name:<34}{'kb=' + kb.name:<15}error=not_found: file does not exist")
                exit_code = 1
                continue
            result = ingest_file(
                db,
                path,
                kb.id,
                force=args.force,
                embed=args.embed,
                max_tokens=args.max_tokens,
                overlap_tokens=args.overlap,
            )
            page_count = db.get_one(Document, result.document_id).page_count
            print(_report_line(path, kb.name, result, page_count, embed=args.embed))
            if result.status == "failed":
                exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

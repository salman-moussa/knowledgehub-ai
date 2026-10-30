"""Format-specific text extraction: PDF, DOCX, TXT and CSV become Blocks, or raise ExtractionError."""
from __future__ import annotations

import csv
import logging
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import docx
import pymupdf
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.config import get_settings

logger = logging.getLogger(__name__)

SUPPORTED_TYPES: dict[str, str] = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".csv": "text/csv",
}
MIN_TEXT_CHARS = 20  # a page with fewer non-whitespace characters has no usable text layer


@dataclass(frozen=True)
class Block:
    """A unit of extracted text with its location."""

    text: str
    page: int | None = None      # 1-based PDF page; None for DOCX, TXT and CSV
    section: str | None = None   # heading text, if the extractor knows it
    atomic: bool = False         # True means never merge with neighbours (CSV rows)
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExtractedDocument:
    path: Path
    mime_type: str
    page_count: int | None
    blocks: list[Block]


class ExtractionError(Exception):
    """A file that cannot be turned into text. `code` is machine-readable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def extract(path: Path) -> ExtractedDocument:
    """Dispatch on file extension."""
    suffix = path.suffix.lower()
    mime_type = SUPPORTED_TYPES.get(suffix)
    if mime_type is None:
        raise ExtractionError("unsupported_type", f"{path.name}: file type {suffix or '(none)'} is not supported.")
    size = path.stat().st_size
    max_mb = get_settings().max_upload_mb
    if size > max_mb * 1024 * 1024:
        raise ExtractionError("too_large", f"{path.name} is larger than {max_mb} MB.")

    page_count: int | None = None
    if suffix == ".pdf":
        blocks, page_count = _extract_pdf(path)
    elif suffix == ".docx":
        blocks = _extract_docx(path)
    elif suffix == ".txt":
        blocks = _extract_txt(path)
    else:
        blocks = _extract_csv(path)

    if not any(b.text.strip() for b in blocks):
        raise ExtractionError("empty", f"{path.name} contains no text.")
    logger.debug("extracted", extra={"file": path.name, "size_bytes": size, "blocks": len(blocks)})
    return ExtractedDocument(path=path, mime_type=mime_type, page_count=page_count, blocks=blocks)


def _extract_pdf(path: Path) -> tuple[list[Block], int]:
    try:
        doc = pymupdf.open(path)
    except (pymupdf.FileDataError, RuntimeError) as exc:
        raise ExtractionError("parse_error", "PDF could not be parsed (damaged or not a PDF).") from exc
    with doc:
        if doc.needs_pass:
            raise ExtractionError("encrypted", "PDF is password-protected.")
        blocks = [Block(text=page.get_text("text"), page=page.number + 1) for page in doc.pages()]
        page_count = doc.page_count
    if not any(len("".join(b.text.split())) >= MIN_TEXT_CHARS for b in blocks):
        raise ExtractionError(
            "no_text_layer",
            f"No text layer found on any of {page_count} pages; the PDF looks scanned. "
            "OCR is not supported in this course version.",
        )
    return blocks, page_count


def _extract_docx(path: Path) -> list[Block]:
    try:
        document = docx.Document(str(path))
    except (PackageNotFoundError, zipfile.BadZipFile) as exc:
        raise ExtractionError("parse_error", f"{path.name} could not be parsed as DOCX.") from exc
    parts: list[str] = []
    for item in document.iter_inner_content():
        if isinstance(item, Paragraph):
            text = item.text.strip()
            style = item.style.name if item.style is not None else ""
            if text and style.startswith("Heading ") and style[8:].isdigit():
                text = f"{'#' * int(style[8:])} {text}"
            if text:
                parts.append(text)
        elif isinstance(item, Table):
            parts.append("\n".join(" | ".join(cell.text.strip() for cell in row.cells) for row in item.rows))
    return [Block(text="\n\n".join(parts))]


def _extract_txt(path: Path) -> list[Block]:
    try:
        with open(path, encoding="utf-8-sig") as f:
            return [Block(text=f.read())]
    except UnicodeDecodeError as exc:
        raise ExtractionError("encoding_error", f"{path.name} is not valid UTF-8 text.") from exc


def _extract_csv(path: Path) -> list[Block]:
    blocks: list[Block] = []
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            for n, row in enumerate(csv.DictReader(f), start=1):
                lines = [f"{key}: {value.strip()}" for key, value in row.items() if key and value and value.strip()]
                if lines:
                    blocks.append(Block(text="\n".join(lines), atomic=True, meta={"row": n}))
    except (UnicodeDecodeError, csv.Error) as exc:
        raise ExtractionError("parse_error", f"{path.name} could not be parsed as UTF-8 CSV.") from exc
    return blocks

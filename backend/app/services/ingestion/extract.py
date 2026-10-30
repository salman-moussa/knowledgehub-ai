"""Format-specific text extraction. Interfaces are provided; bodies are TODO(lab-03)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SUPPORTED_TYPES: dict[str, str] = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".csv": "text/csv",
}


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
    """Dispatch on file extension. TODO(lab-03): implement with the agent."""
    raise NotImplementedError

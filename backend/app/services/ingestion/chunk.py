"""Recursive chunker with a token budget, overlap and page metadata. TODO(lab-03): implement the marked functions.

Phase 1 (`_to_pieces`, provided) cuts every block into pieces of at most `overlap_tokens`.
Phase 2 (`chunk_blocks`) merges pieces greedily into chunks of at most `max_tokens`.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import tiktoken

from app.services.ingestion.extract import Block

SEPARATORS = ["\n\n", "\n", ". ", " "]
DEFAULT_MAX_TOKENS = 600
DEFAULT_OVERLAP_TOKENS = 90
MIN_TOKENS_BEFORE_HEADING_BREAK = 50
# A heading line: "## Filter selection" (DOCX extractor) or a numbered title such as "6.1 Cartridge replacement"
# (PDF). A numbered line that ends with sentence punctuation is a list item, not a heading.
HEADING_LINE = re.compile(r"^(?:#{1,6} +(.+)|(\d+(?:\.\d+)* +[A-Z][^\n]{0,80}(?<![.!?:;,])))$", re.MULTILINE)


@lru_cache(maxsize=1)
def _encoding() -> tiktoken.Encoding:
    return tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    """Tokens in cl100k_base: an approximation of the embedding model's tokenizer."""
    return len(_encoding().encode(text, disallowed_special=()))


def _hard_split(text: str, max_tokens: int) -> list[str]:
    """Last resort for text without separators: cut every max_tokens tokens."""
    ids = _encoding().encode(text, disallowed_special=())
    return [_encoding().decode(ids[i : i + max_tokens]) for i in range(0, len(ids), max_tokens)]


@dataclass(frozen=True)
class Piece:
    text: str
    tokens: int
    page: int | None = None
    section: str | None = None
    atomic: bool = False
    starts_section: bool = False  # the piece begins with a heading line
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Chunk:
    chunk_index: int
    content: str
    token_count: int
    page_start: int | None
    page_end: int | None
    section: str | None
    metadata: dict[str, Any]


def split_text(text: str, max_tokens: int, separators: list[str] = SEPARATORS) -> list[str]:
    """Split text into pieces of at most max_tokens, preferring earlier separators.

    1. If text fits, return [text].
    2. If no separators are left, return _hard_split(text, max_tokens).
    3. Split on separators[0]. If that gives one part, retry with separators[1:].
    4. Re-attach the separator to every part except the last (no text lost).
    5. Skip parts that are only whitespace; recurse on each other part with
       separators[1:] and collect the results.
    """
    raise NotImplementedError  # TODO(lab-03)


def _heading(text: str) -> str | None:
    """The heading text if `text` starts with a heading line, else None."""
    match = HEADING_LINE.match(text.split("\n", 1)[0])
    return (match.group(1) or match.group(2)).strip() if match else None


def _sections(text: str) -> list[str]:
    """Cut text before every heading line, so each heading starts a new part."""
    starts = sorted({0, *(m.start() for m in HEADING_LINE.finditer(text))})
    parts = [text[a:b] for a, b in zip(starts, [*starts[1:], len(text)], strict=True)]
    return [part for part in parts if part.strip()]


def _to_pieces(blocks: list[Block], max_tokens: int, piece_tokens: int) -> Iterator[Piece]:
    """Phase 1 (provided): split every block into pieces of at most piece_tokens.

    A heading line always starts a new piece and becomes the section of the pieces after it.
    Atomic blocks (CSV rows) stay whole; only a row larger than max_tokens is split.
    """
    section: str | None = None
    for block in blocks:
        if block.atomic:
            for part in split_text(block.text, max_tokens):
                yield Piece(part, count_tokens(part), block.page, block.section, atomic=True, meta=block.meta)
            continue
        section = block.section or section
        # The blank line keeps the last piece of a block apart from the first piece of the next block.
        for part_of_block in _sections(block.text + "\n\n"):
            heading = _heading(part_of_block)
            section = heading or section
            for i, text in enumerate(split_text(part_of_block, piece_tokens)):
                starts = heading is not None and i == 0
                yield Piece(text, count_tokens(text), block.page, section, starts_section=starts, meta=block.meta)


def _make_chunk(index: int, pieces: list[Piece], base: dict[str, Any]) -> Chunk:
    """Provided: content, token count, page range, section and metadata of one chunk."""
    content = "".join(p.text for p in pieces).strip()
    pages = [p.page for p in pieces if p.page is not None]
    # The section a chunk is about: its first heading, else the section it continues.
    section = next((p.section for p in pieces if p.starts_section), pieces[0].section)
    metadata = dict(base)
    for piece in pieces:
        metadata.update(piece.meta)
    return Chunk(
        chunk_index=index,
        content=content,
        token_count=count_tokens(content),
        page_start=min(pages, default=None),
        page_end=max(pages, default=None),
        section=section,
        metadata=metadata,
    )


def _overlap_tail(pieces: list[Piece], overlap_tokens: int) -> list[Piece]:
    """Walk backwards from the last piece, collecting whole pieces while the total
    stays <= overlap_tokens. Return them in original order. Build a new list."""
    raise NotImplementedError  # TODO(lab-03)


def chunk_blocks(
    blocks: list[Block],
    max_tokens: int = DEFAULT_MAX_TOKENS,          # 600
    overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,  # 90
    base_metadata: dict[str, Any] | None = None,
) -> list[Chunk]:
    if not 0 <= overlap_tokens <= max_tokens // 2:
        raise ValueError("overlap_tokens must be between 0 and max_tokens // 2")
    base = base_metadata or {}
    piece_tokens = overlap_tokens or max_tokens   # pieces small enough to fill the overlap
    chunks: list[Chunk] = []
    current: list[Piece] = []

    def size(ps: list[Piece]) -> int:
        return sum(p.tokens for p in ps)

    for piece in _to_pieces(blocks, max_tokens, piece_tokens):
        # TODO(lab-03) 1: atomic piece -> flush `current` (if any) as a chunk,
        #                 then emit the piece as its own chunk, reset, continue.
        # TODO(lab-03) 2: heading_break = piece.starts_section and
        #                 size(current) >= MIN_TOKENS_BEFORE_HEADING_BREAK
        # TODO(lab-03) 3: if current is non-empty and (heading_break or the piece
        #                 would push size over max_tokens): flush current, then
        #                 start the next chunk empty after a heading break,
        #                 otherwise with _overlap_tail(current, overlap_tokens).
        # TODO(lab-03) 4: append the piece to current.
        raise NotImplementedError
    if current:
        chunks.append(_make_chunk(len(chunks), current, base))
    return chunks

"""Cleaning rules for extracted text."""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import replace

from app.services.ingestion.extract import Block

INVISIBLE = dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\u2060\ufeff"))
PAGE_NUMBER_LINE = re.compile(
    r"^\s*(page\s+\d+(\s+of\s+\d+)?|[-–—]?\s*\d{1,4}\s*[-–—]?|\d+\s*/\s*\d+)\s*$",
    re.IGNORECASE,
)
SOFT_WRAP = re.compile(r"(?<=[^\n.!?:;])\n(?=[a-z])")
SPACES = re.compile(r"[ \t]+")
MANY_NEWLINES = re.compile(r"\n{3,}")
WRAPPED_HYPHEN = re.compile(r"([a-z])-\n([a-z])")


def normalise_unicode(text: str) -> str:
    """Rules 1-2: NFKC normalisation, then delete INVISIBLE characters."""
    return unicodedata.normalize("NFKC", text).translate(INVISIBLE)


def collapse_whitespace(text: str) -> str:
    """Rule 3: SPACES -> one space, strip each line, 3+ newlines -> 2, strip ends."""
    lines = (SPACES.sub(" ", line).strip() for line in text.split("\n"))
    return MANY_NEWLINES.sub("\n\n", "\n".join(lines)).strip()


def _signature(line: str) -> str:
    """Digit-insensitive form so 'Page 3 of 24' and 'Page 4 of 24' match."""
    return re.sub(r"\d+", "#", line.strip().lower())


def find_repeated_edge_lines(pages: list[str], edge: int = 2, min_ratio: float = 0.5) -> set[str]:
    """Rule 4a: signatures of edge lines repeated on >= min_ratio of pages.

    Fewer than 3 pages: return an empty set. For each page take the first and
    last `edge` non-empty lines, count each signature once per page, and keep
    signatures seen on at least max(2, ceil(len(pages) * min_ratio)) pages.
    """
    if len(pages) < 3:
        return set()
    counts: Counter[str] = Counter()
    for text in pages:
        lines = [line for line in text.split("\n") if line.strip()]
        counts.update({_signature(line) for line in lines[:edge] + lines[-edge:]})
    threshold = max(2, math.ceil(len(pages) * min_ratio))
    return {sig for sig, n in counts.items() if n >= threshold}


def drop_edge_lines(text: str, is_noise: Callable[[str], bool], edge: int = 2) -> str:
    """Rule 4b: remove lines where is_noise(line) is true, but only if the line is
    one of the first or last `edge` NON-EMPTY lines. Keep everything else."""
    lines = text.split("\n")
    content = [i for i, line in enumerate(lines) if line.strip()]
    edges = set(content[:edge] + content[-edge:])
    return "\n".join(line for i, line in enumerate(lines) if not (i in edges and is_noise(line)))


def dehyphenate(text: str) -> str:
    """Rule 5: 'main-\\ntenance' -> 'maintenance'; 'HX-\\n200' unchanged."""
    return WRAPPED_HYPHEN.sub(r"\1\2", text)


def unwrap_lines(text: str) -> str:
    """Rule 6: replace each SOFT_WRAP newline with a space."""
    return SOFT_WRAP.sub(" ", text)


def clean_blocks(blocks: list[Block]) -> list[Block]:
    """Provided. CSV rows (atomic) only get rules 1-3."""
    pages = [
        collapse_whitespace(normalise_unicode(b.text))
        for b in blocks
        if b.page is not None and not b.atomic
    ]
    repeated = find_repeated_edge_lines(pages)

    def is_noise(line: str) -> bool:
        return bool(PAGE_NUMBER_LINE.match(line)) or _signature(line) in repeated

    cleaned: list[Block] = []
    for block in blocks:
        text = collapse_whitespace(normalise_unicode(block.text))
        if not block.atomic:
            text = drop_edge_lines(text, is_noise)
            text = collapse_whitespace(unwrap_lines(dehyphenate(text)))
        if text:
            cleaned.append(replace(block, text=text))
    return cleaned

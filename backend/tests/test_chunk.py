"""Recursive chunker (Lab 03, steps 4-6)."""

import pytest

from app.services.ingestion.chunk import Chunk, chunk_blocks, count_tokens, split_text
from app.services.ingestion.extract import Block


def facts(n: int, start: int = 1) -> str:
    """n distinct sentences of about ten tokens each."""
    return "".join(f"Fact {i} says the dock opens at {i % 12 + 6} hours. " for i in range(start, start + n))


def paragraphs(count: int, sentences: int) -> str:
    return "\n\n".join(facts(sentences, start=p * sentences).strip() for p in range(count))


def shared_overlap(a: Chunk, b: Chunk) -> str:
    """The longest end of a.content that is also the start of b.content."""
    for k in range(min(len(a.content), len(b.content)), 0, -1):
        if a.content[-k:] == b.content[:k]:
            return a.content[-k:]
    return ""


def test_short_text_is_one_chunk() -> None:
    [chunk] = chunk_blocks([Block(text="Wear the mask before you enter the work area.", page=4)])
    assert chunk.content == "Wear the mask before you enter the work area."
    assert chunk.token_count == count_tokens(chunk.content)
    assert (chunk.page_start, chunk.page_end, chunk.chunk_index) == (4, 4, 0)


def test_chunks_respect_token_budget() -> None:
    chunks = chunk_blocks([Block(text=paragraphs(40, 7), page=1)], max_tokens=600, overlap_tokens=90)
    assert len(chunks) > 5
    assert all(c.token_count <= 600 for c in chunks), [c.token_count for c in chunks]
    assert max(c.token_count for c in chunks) > 450  # chunks are filled, not cut early


def test_overlap_repeats_tail_of_previous_chunk() -> None:
    chunks = chunk_blocks([Block(text=facts(200), page=1)], max_tokens=200, overlap_tokens=30)
    assert len(chunks) > 3
    for a, b in zip(chunks, chunks[1:]):
        overlap = shared_overlap(a, b)
        assert overlap.startswith("Fact "), (a.chunk_index, overlap)  # whole sentences, not cut mid-way
        assert count_tokens(overlap) <= 30


def test_zero_overlap_loses_no_words() -> None:
    text = paragraphs(10, 15)
    chunks = chunk_blocks([Block(text=text, page=1)], max_tokens=150, overlap_tokens=0)
    assert len(chunks) > 3
    assert " ".join(c.content for c in chunks).split() == text.split()


def test_page_range_across_pages() -> None:
    blocks = [Block(text=facts(25, start=page * 100), page=page) for page in (1, 2, 3)]
    chunks = chunk_blocks(blocks, max_tokens=600, overlap_tokens=90)
    assert chunks[0].page_start == 1
    assert chunks[-1].page_end == 3
    assert any(c.page_end > c.page_start for c in chunks if c.page_start and c.page_end)
    assert all(1 <= c.page_start <= c.page_end <= 3 for c in chunks if c.page_start and c.page_end)


def test_heading_starts_new_chunk_and_sets_section() -> None:
    text = facts(10) + "\n6.1 Cartridge replacement\nReplace both cartridges every 40 hours of use."
    chunks = chunk_blocks([Block(text=text, page=12)])
    assert len(chunks) == 2
    assert chunks[0].section is None
    assert chunks[1].content.startswith("6.1 Cartridge replacement")
    assert chunks[1].section == "6.1 Cartridge replacement"


def test_atomic_rows_never_merged() -> None:
    rows = [Block(text=f"sku: HX-{n}\nname: Part {n}", atomic=True, meta={"row": n}) for n in (1, 2, 3)]
    chunks = chunk_blocks([Block(text="Product catalogue 2026."), *rows], base_metadata={"filename": "cat.csv"})
    assert [c.content for c in chunks] == ["Product catalogue 2026.", *(r.text for r in rows)]
    assert [c.metadata.get("row") for c in chunks] == [None, 1, 2, 3]
    assert all(c.metadata["filename"] == "cat.csv" for c in chunks)


def test_chunk_index_is_sequential() -> None:
    chunks = chunk_blocks([Block(text=paragraphs(20, 10), page=1)], max_tokens=300, overlap_tokens=45)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def test_hard_split_for_unbreakable_text() -> None:
    text = "HX200" * 400  # no separator at all
    pieces = split_text(text, 100)
    assert len(pieces) > 1
    assert all(count_tokens(p) <= 100 for p in pieces)
    assert "".join(pieces) == text


def test_rejects_overlap_over_half_budget() -> None:
    with pytest.raises(ValueError, match="overlap_tokens"):
        chunk_blocks([Block(text="Short text.")], max_tokens=100, overlap_tokens=51)
    # exactly half the budget is allowed
    assert len(chunk_blocks([Block(text="Short text.")], max_tokens=100, overlap_tokens=50)) == 1


def test_overlap_never_crosses_heading_break() -> None:
    intro = "The respirator protects against dust and paint spray. " * 12
    text = intro + "\n\n## 4.2 Filter selection\n\nUse the A2 cartridge for paint spray."
    chunks = chunk_blocks([Block(text=text, page=7)], max_tokens=600, overlap_tokens=90)
    assert len(chunks) == 2
    assert chunks[1].content.startswith("## 4.2 Filter selection")
    assert "respirator protects" not in chunks[1].content
    assert chunks[1].section == "4.2 Filter selection"

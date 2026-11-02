"""validate_citations() and to_citation() (Lab 05, step 5, Prompt F.1). Pure functions: no database, no network."""

from uuid import uuid4

from app.schemas import SearchHit
from app.services.retrieval.context import ContextSource, to_citation, validate_citations


def source(n: int, content: str = "", page: int | None = 1) -> ContextSource:
    hit = SearchHit(chunk_id=100 + n, document_id=uuid4(), filename=f"doc{n}.pdf", page_start=page, page_end=page,
                    section=None, content=content or f"Content of source {n}.", score=0.8)
    return ContextSource(n=n, hit=hit)


SOURCES = [source(1), source(2)]


def test_valid_markers_kept_in_first_use_order() -> None:
    check = validate_citations("X [2]. Y [1].", SOURCES)

    assert check.text == "X [2]. Y [1]."
    assert [c.n for c in check.citations] == [2, 1]  # reading order, not sorted
    assert [c.chunk_id for c in check.citations] == [102, 101]
    assert check.invalid == []


def test_invalid_markers_removed_and_reported() -> None:
    check = validate_citations("A [1]. B [7]. C [9].", SOURCES)

    assert check.text == "A [1]. B. C."
    assert [c.n for c in check.citations] == [1]
    assert check.invalid == [7, 9]

    only_invalid = validate_citations("The warranty is 24 months [7].", SOURCES)
    assert only_invalid.text == "The warranty is 24 months."
    assert only_invalid.citations == []
    assert only_invalid.invalid == [7]


def test_grouped_markers_split() -> None:
    check = validate_citations("A [1]. B [2, 7].", SOURCES)

    assert check.text == "A [1]. B [2]."
    assert [c.n for c in check.citations] == [1, 2]
    assert check.invalid == [7]
    assert validate_citations("Both agree [1,2].", SOURCES).text == "Both agree [1][2]."


def test_year_in_brackets_not_treated_as_citation() -> None:
    check = validate_citations("The [2026] policy applies [1].", SOURCES)

    assert check.text == "The [2026] policy applies [1]."
    assert [c.n for c in check.citations] == [1]
    assert check.invalid == []


def test_duplicate_markers_cited_once() -> None:
    check = validate_citations("A [1]. B [1][2]. C [2, 1].", SOURCES)

    assert check.text == "A [1]. B [1][2]. C [2][1]."
    assert [c.n for c in check.citations] == [1, 2]


def test_snippet_is_truncated_to_200_chars() -> None:
    long = source(3, content="word   \n" * 100)  # whitespace is collapsed before cutting
    citation = to_citation(long)

    assert len(citation.snippet) == 200
    assert citation.snippet.endswith("...")
    assert "  " not in citation.snippet and "\n" not in citation.snippet
    assert to_citation(source(4, content="Short  text.\n")).snippet == "Short text."
    assert to_citation(source(5, page=None)).page_start is None


def test_no_markers_gives_no_citations() -> None:
    check = validate_citations("Carry-over is limited to five days.", SOURCES)

    assert check.text == "Carry-over is limited to five days."
    assert check.citations == []
    assert check.invalid == []

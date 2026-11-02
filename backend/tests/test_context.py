"""build_context(): order, duplicates, numbering, token budget and headers (Lab 05, step 1). No database, no network."""

from app.services.ingestion.chunk import count_tokens
from app.services.retrieval.context import build_context


def test_numbers_sources_in_rank_order(make_hit) -> None:
    hits = [make_hit(30, "a.pdf", 4, score=0.9), make_hit(10, "b.pdf", 2, score=0.8),
            make_hit(20, "c.pdf", 9, score=0.7)]

    context = build_context(hits, budget_tokens=2500)

    assert [s.n for s in context.sources] == [1, 2, 3]
    assert [s.hit.chunk_id for s in context.sources] == [30, 10, 20]  # best first, never re-sorted by id
    assert context.text.startswith("[1] a.pdf, page 4\nFact 30 from a.pdf.")
    assert context.text.index("[2] b.pdf") < context.text.index("[3] c.pdf")


def test_skips_duplicate_chunks(make_hit) -> None:
    first = make_hit(1, "handbook_v3.pdf", 18, content="7.4 Carry-over. You may carry over up to five days.")
    same_id = make_hit(1, "handbook_v3.pdf", 18, content="7.4 Carry-over. You may carry over up to five days.")
    other = make_hit(2, "leave_policy_2026.docx", None)
    same_text = make_hit(3, "handbook_v2.pdf", 17, content="  7.4 CARRY-OVER.\nYou may  carry over up to five days. ")

    context = build_context([first, same_id, other, same_text], budget_tokens=2500)

    assert [s.n for s in context.sources] == [1, 2]
    assert [s.hit.chunk_id for s in context.sources] == [1, 2]
    assert context.skipped_duplicates == 2
    assert "handbook_v2.pdf" not in context.text


def test_respects_token_budget(make_hit) -> None:
    small = "Carry-over rule {}: up to five unused days, used by 31 March."
    hits = [
        make_hit(1, "a.pdf", 1, content=small.format(1)),
        make_hit(2, "b.pdf", 2, content="word " * 400),  # far too large: skipped, the loop continues
        make_hit(3, "c.pdf", 3, content=small.format(3)),
        make_hit(4, "d.pdf", 4, content=small.format(4)),
    ]

    context = build_context(hits, budget_tokens=100)

    assert len(context.sources) == 3
    assert [s.hit.chunk_id for s in context.sources] == [1, 3, 4]
    assert [s.n for s in context.sources] == [1, 2, 3]  # a skipped chunk takes no number
    assert context.skipped_budget == 1
    assert context.token_count == count_tokens(context.text) <= 100


def test_header_includes_file_page_and_section(make_hit) -> None:
    hits = [
        make_hit(1, "employee_handbook_v3.pdf", 18, section="7.4 Carry-over"),
        make_hit(2, "leave_policy_2026.docx", None, section="3.4 Carry-over"),
        make_hit(3, "warranty_and_returns_policy.pdf", 3, page_end=4),
    ]

    lines = build_context(hits, budget_tokens=2500).text.splitlines()

    assert '[1] employee_handbook_v3.pdf, page 18, section "7.4 Carry-over"' in lines
    assert '[2] leave_policy_2026.docx, section "3.4 Carry-over"' in lines  # no page for DOCX
    assert "[3] warranty_and_returns_policy.pdf, pages 3-4" in lines


def test_empty_hits_give_empty_context() -> None:
    context = build_context([], budget_tokens=2500)

    assert context.text == ""
    assert context.sources == []
    assert context.token_count == 0
    assert context.skipped_duplicates == 0
    assert context.skipped_budget == 0

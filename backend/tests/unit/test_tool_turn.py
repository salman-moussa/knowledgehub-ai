"""rag.finalize_tool_turn() (Session 8): which answers of a tool turn are kept, and which still abstain."""

from app.services import rag
from app.services.retrieval.context import build_context


def test_cited_document_answer_keeps_its_citations(make_hit) -> None:
    context = build_context([make_hit(1, "HX-200_respirator_manual.pdf", 12)], 2500)

    final = rag.finalize_tool_turn("Replace the cartridges every 40 hours of use [1].", context, used_tools=True)

    assert (final.abstained, final.reason, [c.n for c in final.citations]) == (False, "answered", [1])


def test_tool_answer_and_no_source_answer_are_kept(make_hit) -> None:
    context = build_context([make_hit(1, "warranty_and_returns_policy.pdf", 2)], 2500)

    live = rag.finalize_tool_turn("Rotterdam has 128 available [7].", context, used_tools=True)
    refusal = rag.finalize_tool_turn("I cannot access order data.", None, used_tools=False)

    assert (live.answer, live.reason, live.invalid_citations) == ("Rotterdam has 128 available.", "tool_answer", [7])
    assert (refusal.answer, refusal.abstained, refusal.reason) == ("I cannot access order data.", False, "no_sources")


def test_uncited_answer_with_sources_and_no_tool_still_abstains(make_hit) -> None:
    context = build_context([make_hit(1, "warranty_and_returns_policy.pdf", 2)], 2500)

    uncited = rag.finalize_tool_turn("The warranty is 99 years.", context, used_tools=False)
    abstained = rag.finalize_tool_turn(rag.ABSTENTION, None, used_tools=False)

    assert (uncited.answer, uncited.reason) == (rag.ABSTENTION, "no_valid_citation")
    assert (abstained.abstained, abstained.reason) == (True, "model_not_found")

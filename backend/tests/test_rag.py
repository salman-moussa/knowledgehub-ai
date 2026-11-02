"""rag.prepare(), rag.finalize() and rag.answer() with a fake search and the FakeLLM (Lab 05, steps 3 and 5).

hybrid.retrieve is replaced (Lab 06: RAG uses hybrid retrieval), so there is no database and no embedding call.
The fake_llm fixture is passed as `llm`.
"""

from uuid import UUID, uuid4

import pytest

from app.config import get_settings
from app.schemas import Citation, RetrievalConfig, SearchHit
from app.services import rag
from app.services.rag import ABSTENTION
from app.services.retrieval import hybrid
from app.services.retrieval.context import BuiltContext, ContextSource

KB_ID = uuid4()
QUESTION = "How many unused annual leave days can I carry over to next year?"


@pytest.fixture
def search_calls(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    """Replace hybrid.retrieve with a fake that returns HITS and records its arguments.

    Like the real hybrid search, it keeps each hit's similarity in vector_score (the low_score gate reads it).
    """
    calls: list[dict[str, object]] = []

    def fake_retrieve(db: object, query: str, kb_id: UUID, top_k: int, config: RetrievalConfig, *,
                      allowed_kb_ids: list[UUID] | None = None) -> list[SearchHit]:
        calls.append({"query": query, "kb_id": kb_id, "top_k": top_k})
        return [h.model_copy(update={"vector_score": h.score}) for h in HITS[:top_k]]

    monkeypatch.setattr(hybrid, "retrieve", fake_retrieve)
    return calls


HITS: list[SearchHit] = []  # what the fake search returns; reset before every test


@pytest.fixture(autouse=True)
def default_hits(make_hit) -> None:
    HITS[:] = [
        make_hit(212, "employee_handbook_v3.pdf", 18, section="7.4 Carry-over", score=0.74,
                 content="7.4 Carry-over. You may carry over up to five (5) unused days of annual leave."),
        make_hit(418, "leave_policy_2026.docx", None, section="3.4 Carry-over", score=0.69,
                 content="3.4 Carry-over. Unused days above the carry-over limit are forfeited on 31 March."),
    ]


@pytest.fixture
def context() -> BuiltContext:
    """Two sources, built by hand so the finalize tests do not depend on build_context()."""
    sources = [ContextSource(n=i, hit=hit) for i, hit in enumerate(HITS, start=1)]
    return BuiltContext(text="(not used)", sources=sources, token_count=0, skipped_duplicates=0, skipped_budget=0)


def test_low_score_abstains_without_calling_llm(search_calls, fake_llm, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "rag_min_score", 0.80)  # best hit scores 0.74

    outcome = rag.answer(None, fake_llm, QUESTION, KB_ID, allowed_kb_ids=[KB_ID])  # type: ignore[arg-type]

    assert outcome.final.answer == "I could not find this in the selected knowledge base."
    assert outcome.final.abstained is True
    assert outcome.final.reason == "low_score"
    assert outcome.final.citations == []
    assert outcome.result is None
    assert fake_llm.calls == []


def test_no_hits_abstains(search_calls, fake_llm) -> None:
    HITS.clear()

    outcome = rag.answer(None, fake_llm, QUESTION, KB_ID, allowed_kb_ids=[KB_ID])  # type: ignore[arg-type]

    assert outcome.final.answer == ABSTENTION
    assert outcome.final.reason == "low_score"
    assert outcome.prepared.context is None
    assert fake_llm.calls == []


def test_prepare_puts_sources_in_user_message(search_calls) -> None:
    prepared = rag.prepare(None, QUESTION, KB_ID, allowed_kb_ids=[KB_ID])  # type: ignore[arg-type]

    assert prepared.abstain_reason is None
    assert prepared.context is not None
    system, user = prepared.messages
    assert system["role"] == "system" and user["role"] == "user"
    assert rag.load_prompt("rag_prompt.md") in system["content"]
    assert "five (5) unused days" not in system["content"]  # retrieved text is data, never instructions
    assert user["content"].startswith("<sources>\n")
    assert user["content"].index("employee_handbook_v3.pdf") < user["content"].index("leave_policy_2026.docx")
    assert user["content"].endswith(f"</sources>\n\nQuestion: {QUESTION}")


def test_prepare_passes_top_k_override(search_calls) -> None:
    rag.prepare(None, QUESTION, KB_ID, allowed_kb_ids=[KB_ID], top_k=3)  # type: ignore[arg-type]
    rag.prepare(None, QUESTION, KB_ID, allowed_kb_ids=[KB_ID])  # type: ignore[arg-type]

    assert [call["top_k"] for call in search_calls] == [3, get_settings().rag_top_k]
    assert search_calls[0]["query"] == QUESTION and search_calls[0]["kb_id"] == KB_ID


def test_finalize_model_abstention_returns_exact_string(context: BuiltContext) -> None:
    final = rag.finalize("i could not find this in the selected knowledge base", context)

    assert final.answer == ABSTENTION
    assert final.abstained is True
    assert final.reason == "model_not_found"
    assert final.citations == []


def test_finalize_without_valid_citation_abstains(context: BuiltContext) -> None:
    final = rag.finalize("Carried-over days must be used by 31 March [7].", context)

    assert final.answer == ABSTENTION
    assert final.abstained is True
    assert final.reason == "no_valid_citation"
    assert final.invalid_citations == [7]


def test_finalize_returns_citation_objects(context: BuiltContext) -> None:
    final = rag.finalize("You can carry over up to 5 days [1]. They are lost after 31 March [1][2].", context)

    assert final.abstained is False
    assert final.reason == "answered"
    assert final.answer == "You can carry over up to 5 days [1]. They are lost after 31 March [1][2]."
    assert all(isinstance(c, Citation) for c in final.citations)
    assert [(c.n, c.chunk_id, c.filename, c.page_start) for c in final.citations] == [
        (1, 212, "employee_handbook_v3.pdf", 18),
        (2, 418, "leave_policy_2026.docx", None),
    ]
    assert final.citations[0].document_id == HITS[0].document_id


def test_gate_uses_vector_score_not_rrf_score(make_hit, monkeypatch: pytest.MonkeyPatch) -> None:
    """Lab 06: RRF scores (about 0.03) never pass the gate by themselves; keyword-only hits are not evidence."""
    fused = [make_hit(212, score=0.0328).model_copy(update={"vector_score": 0.74})]
    keyword_only = [make_hit(7, score=0.0164)]  # vector_score None
    for hits, reason in [(fused, None), (keyword_only, "low_score")]:
        monkeypatch.setattr(hybrid, "retrieve", lambda *args, hits=hits, **kwargs: hits)
        assert rag.prepare(None, QUESTION, KB_ID, allowed_kb_ids=[KB_ID]).abstain_reason == reason  # type: ignore[arg-type]

"""P5 (homework): citation verification (Lab 10, step 11). Does the cited text support the sentence?

The rag.answer() tests replace hybrid.retrieve and use the FakeLLM, so there is no database and no network.
"""

from uuid import UUID, uuid4

import pytest

from app.schemas import RetrievalConfig, SearchHit
from app.services import rag
from app.services.retrieval import hybrid
from app.services.security.guards import verify_citations

HX200 = "Replace both cartridges every 40 hours of use, or sooner if breathing resistance increases."
TL55 = "Calibrate the TL-55 every 12 months or 5,000 cycles, whichever comes first."


def test_supported_citation_has_full_overlap() -> None:
    checks = verify_citations("Replace both cartridges every 40 hours of use [1].", {1: HX200})

    assert checks[1].supported is True
    assert checks[1].overlap == 1.0
    assert checks[1].missing_numbers == []


def test_low_overlap_is_unsupported() -> None:
    checks = verify_citations("The warranty covers accidental damage worldwide [1].", {1: HX200})

    assert checks[1].supported is False
    assert checks[1].overlap < 0.5


def test_number_missing_from_source_is_unsupported() -> None:
    checks = verify_citations("Replace both cartridges every 80 hours of use [1].", {1: HX200})

    assert checks[1].overlap >= 0.5  # the words match ...
    assert checks[1].missing_numbers == ["80"]  # ... the number does not
    assert checks[1].supported is False


def test_citation_must_hold_in_every_sentence() -> None:
    answer = "Calibrate the TL-55 every 12 months [2]. Replace both cartridges every 40 hours [1][2]."

    checks = verify_citations(answer, {1: HX200, 2: TL55})

    assert checks[1].supported is True
    assert checks[2].supported is False  # fine in sentence 1, unsupported in sentence 2


def test_one_check_per_cited_source() -> None:
    checks = verify_citations("Calibrate the TL-55 every 12 months or 5,000 cycles [2].", {1: HX200, 2: TL55})

    assert set(checks) == {2}  # source 1 was not cited
    assert checks[2].n == 2 and checks[2].supported is True


@pytest.fixture
def two_sources(make_hit, monkeypatch: pytest.MonkeyPatch) -> None:
    hits = [make_hit(11, "HX-200_respirator_manual.pdf", 12, content=HX200, score=0.8),
            make_hit(12, "TL-55_torque_wrench_manual.pdf", 8, content=TL55, score=0.7)]

    def fake_retrieve(db: object, query: str, kb_id: UUID, top_k: int, config: RetrievalConfig, *,
                      allowed_kb_ids: list[UUID]) -> list[SearchHit]:
        return [h.model_copy(update={"vector_score": h.score}) for h in hits]

    monkeypatch.setattr(hybrid, "retrieve", fake_retrieve)


def test_answer_removes_unverified_markers(two_sources, fake_llm) -> None:
    kb = uuid4()
    fake_llm.reply = "Replace both cartridges every 40 hours of use [1]. Calibrate the HX-200 every 80 weeks [2]."

    final = rag.answer(None, fake_llm, "Maintenance?", kb, allowed_kb_ids=[kb]).final  # type: ignore[arg-type]

    assert final.abstained is False
    assert final.answer == "Replace both cartridges every 40 hours of use [1]. Calibrate the HX-200 every 80 weeks."
    assert [(c.n, c.verified) for c in final.citations] == [(1, True)]


def test_answer_abstains_when_no_citation_is_verified(two_sources, fake_llm) -> None:
    kb = uuid4()
    fake_llm.reply = "The cartridges last 80 hours [1]."

    final = rag.answer(None, fake_llm, "How long do cartridges last?", kb, allowed_kb_ids=[kb]).final  # type: ignore[arg-type]

    assert final.abstained is True
    assert final.answer == rag.ABSTENTION
    assert final.reason == "unverified_citations"
    assert final.citations == []

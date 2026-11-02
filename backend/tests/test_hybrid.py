"""rrf_scores() and hybrid.search() (Lab 06, pair B). vector.search and keyword.search are fakes: no database."""

from uuid import UUID, uuid4

import pytest

from app.schemas import SearchHit
from app.services.retrieval import hybrid, keyword, vector
from app.services.retrieval.hybrid import rrf_scores

KB_ID = uuid4()


class FakeRetrievers:
    """Holds the chunk ids each fake retriever returns (best first) and records how they were called."""

    def __init__(self) -> None:
        self.vector_ids: list[int] = []
        self.keyword_ids: list[int] = []
        self.calls: list[tuple[str, int, str | None]] = []


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch, make_hit) -> FakeRetrievers:
    state = FakeRetrievers()

    def fake_vector(db: object, query: str, kb_id: UUID, top_k: int = 5, filters: object = None, *,
                    allowed_kb_ids: object = None, embed: object = None) -> list[SearchHit]:
        state.calls.append(("vector", top_k, None))
        ids = state.vector_ids[:top_k]
        return [make_hit(cid, f"doc{cid}.pdf", score=round(0.9 - 0.09 * i, 2)) for i, cid in enumerate(ids)]

    def fake_keyword(db: object, query: str, kb_id: UUID, top_k: int = 10, *, allowed_kb_ids: object = None,
                     match: str = "any") -> list[SearchHit]:
        state.calls.append(("keyword", top_k, match))
        ids = state.keyword_ids[:top_k]
        return [make_hit(cid, f"doc{cid}.pdf", score=round(0.5 - 0.05 * i, 2)) for i, cid in enumerate(ids)]

    monkeypatch.setattr(vector, "search", fake_vector)
    monkeypatch.setattr(keyword, "search", fake_keyword)
    return state


def test_rrf_formula_k60() -> None:
    scores = rrf_scores([[1, 2, 3], [3, 4, 1]])
    assert scores[1] == pytest.approx(1 / 61 + 1 / 63)
    assert scores[3] == pytest.approx(1 / 63 + 1 / 61)
    assert scores[2] == pytest.approx(1 / 62)
    assert scores[4] == pytest.approx(1 / 62)
    assert round(scores[1], 5) == 0.03227


def test_rrf_ties_broken_by_chunk_id(fakes: FakeRetrievers) -> None:
    fakes.vector_ids, fakes.keyword_ids = [1, 2, 3], [3, 4, 1]
    assert [h.chunk_id for h in hybrid.search(None, "q", KB_ID, allowed_kb_ids=[KB_ID])] == [1, 3, 2, 4]  # type: ignore[arg-type]
    fakes.vector_ids, fakes.keyword_ids = [3, 4, 1], [1, 2, 3]  # same scores, lists swapped
    assert [h.chunk_id for h in hybrid.search(None, "q", KB_ID, allowed_kb_ids=[KB_ID])] == [1, 3, 2, 4]  # type: ignore[arg-type]


def test_rrf_weights_scale_contributions(fakes: FakeRetrievers) -> None:
    scores = rrf_scores([[1], [2]], weights=[2.0, 0.5])
    assert scores[1] == pytest.approx(2.0 / 61)
    assert scores[2] == pytest.approx(0.5 / 61)
    fakes.vector_ids, fakes.keyword_ids = [1], [2]
    hits = hybrid.search(None, "q", KB_ID, allowed_kb_ids=[KB_ID], w_vector=1.0, w_keyword=2.0)  # type: ignore[arg-type]
    assert [h.chunk_id for h in hits] == [2, 1]


def test_rrf_requires_one_weight_per_ranking() -> None:
    with pytest.raises(ValueError):
        rrf_scores([[1, 2], [2, 3]], weights=[1.0])


def test_hybrid_merges_duplicate_chunk(fakes: FakeRetrievers) -> None:
    fakes.vector_ids, fakes.keyword_ids = [5, 6], [6, 7]
    hits = hybrid.search(None, "q", KB_ID, allowed_kb_ids=[KB_ID])  # type: ignore[arg-type]
    assert [h.chunk_id for h in hits] == [6, 5, 7]


def test_hybrid_keeps_ranks_and_vector_score(fakes: FakeRetrievers) -> None:
    fakes.vector_ids, fakes.keyword_ids = [5, 6], [6, 7]
    by_id = {h.chunk_id: h for h in hybrid.search(None, "q", KB_ID, allowed_kb_ids=[KB_ID])}  # type: ignore[arg-type]
    both, vector_only, keyword_only = by_id[6], by_id[5], by_id[7]
    assert both.score == pytest.approx(1 / 62 + 1 / 61)
    assert (both.vector_rank, both.keyword_rank, both.vector_score) == (2, 1, pytest.approx(0.81))
    assert (vector_only.vector_rank, vector_only.keyword_rank, vector_only.vector_score) == (1, None, 0.9)
    assert (keyword_only.vector_rank, keyword_only.keyword_rank, keyword_only.vector_score) == (None, 2, None)
    assert keyword_only.filename == "doc7.pdf" and keyword_only.content == "Fact 7 from doc7.pdf."


def test_hybrid_respects_top_k(fakes: FakeRetrievers) -> None:
    fakes.vector_ids, fakes.keyword_ids = list(range(1, 11)), list(range(11, 21))
    hits = hybrid.search(None, "q", KB_ID, allowed_kb_ids=[KB_ID], top_k=3, candidate_k=25, keyword_match="all")  # type: ignore[arg-type]
    assert len(hits) == 3
    assert fakes.calls == [("vector", 25, None), ("keyword", 25, "all")]


def test_both_lists_beat_single_first_place() -> None:
    # chunk 1 is first in the vector list only; chunk 2 is fifth in both lists
    vector_ids = [1, 10, 11, 12, 2]
    keyword_ids = [20, 21, 22, 23, 2]
    scores = rrf_scores([vector_ids, keyword_ids])
    assert scores[2] > scores[1]
    assert round(scores[2], 6) == round(2 / 65, 6) == 0.030769  # 1/65 + 1/65; chunk 1 has only 1/61 = 0.016393

"""POST /api/search with a fake embedder, a fake database session and a stubbed vector.search. No network, no DB."""

from collections.abc import Iterator
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.search import get_embedder
from app.db import get_db
from app.main import app
from app.schemas import SearchFilters, SearchHit
from app.services.embeddings import EmbeddingError
from app.services.retrieval import vector

KB_ID = uuid4()
DOC_ID = uuid4()
HITS = [
    SearchHit(chunk_id=7, document_id=DOC_ID, filename="HX-200_respirator_manual.pdf", page_start=2, page_end=2,
              section="1 Intended use", content="The HX-200 is a reusable half-mask respirator.", score=0.587312),
    SearchHit(chunk_id=9, document_id=DOC_ID, filename="product_catalog_2026.csv", page_start=None, page_end=None,
              section=None, content="sku: HX-200", score=0.51219),
]


class FakeDB:
    """Only what the endpoint uses: db.get(KnowledgeBase, id) finds KB_ID and nothing else."""

    def get(self, model: object, ident: UUID) -> object | None:
        return object() if ident == KB_ID else None


def fake_embedder(texts: list[str]) -> list[list[float]]:
    return [[1.0] + [0.0] * 767 for _ in texts]


def failing_embedder(texts: list[str]) -> list[list[float]]:
    raise EmbeddingError("embedding failed after 6 attempts: RateLimitError")


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[dict[str, object]]]:
    recorded: list[dict[str, object]] = []

    def fake_search(db: object, query: str, kb_id: UUID, top_k: int = 5,
                    filters: SearchFilters | None = None, *, embed: vector.Embedder) -> list[SearchHit]:
        embed([query])  # like the real function: the query is embedded first
        recorded.append({"query": query, "kb_id": kb_id, "top_k": top_k, "filters": filters})
        return HITS[:top_k]

    monkeypatch.setattr(vector, "search", fake_search)
    app.dependency_overrides[get_db] = lambda: FakeDB()
    app.dependency_overrides[get_embedder] = lambda: fake_embedder
    yield recorded
    app.dependency_overrides.clear()


@pytest.fixture
def api(calls: list[dict[str, object]]) -> TestClient:
    return TestClient(app)


def body(**overrides: object) -> dict[str, object]:
    return {"query": "protecting your lungs on a dusty site", "kb_id": str(KB_ID), "top_k": 3, **overrides}


def test_search_returns_ranked_results(api: TestClient, calls: list[dict[str, object]]) -> None:
    filters = {"filenames": ["HX-200_respirator_manual.pdf", "product_catalog_2026.csv"]}
    resp = api.post("/api/search", json=body(filters=filters))
    assert resp.status_code == 200
    data = resp.json()
    assert (data["query"], data["kb_id"], data["mode"], data["top_k"]) == (
        "protecting your lungs on a dusty site", str(KB_ID), "vector", 3)
    assert isinstance(data["latency_ms"], int)
    assert [r["rank"] for r in data["results"]] == [1, 2]
    assert [r["score"] for r in data["results"]] == [0.5873, 0.5122]  # sorted, rounded to 4 decimals
    assert data["results"][0]["filename"] == "HX-200_respirator_manual.pdf"
    assert data["results"][1]["page_start"] is None
    assert calls == [{"query": "protecting your lungs on a dusty site", "kb_id": KB_ID, "top_k": 3,
                      "filters": SearchFilters(**filters)}]


def test_search_validates_top_k(api: TestClient, calls: list[dict[str, object]]) -> None:
    for top_k in (0, 51):
        assert api.post("/api/search", json=body(top_k=top_k)).status_code == 422
    assert api.post("/api/search", json=body(top_k=50)).status_code == 200
    assert len(calls) == 1


def test_search_rejects_empty_query(api: TestClient, calls: list[dict[str, object]]) -> None:
    for query in ("", "   ", "x" * 2001):
        assert api.post("/api/search", json=body(query=query)).status_code == 422
    assert calls == []


def test_search_keyword_mode_returns_501(api: TestClient, calls: list[dict[str, object]]) -> None:
    resp = api.post("/api/search", json=body(mode="keyword"))
    assert resp.status_code == 501
    assert resp.json() == {"detail": {"code": "mode_not_available", "message": "mode 'keyword' is added in Session 6"}}
    assert calls == []


def test_search_unknown_kb_returns_404(api: TestClient, calls: list[dict[str, object]]) -> None:
    resp = api.post("/api/search", json=body(kb_id=str(uuid4())))
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "kb_not_found"
    assert calls == []


def test_search_embedding_failure_returns_503(api: TestClient) -> None:
    app.dependency_overrides[get_embedder] = lambda: failing_embedder
    resp = api.post("/api/search", json=body())
    assert resp.status_code == 503
    assert resp.json() == {
        "detail": {"code": "embedding_unavailable", "message": "embedding service unavailable, try again"}
    }
    assert "RateLimitError" not in resp.text  # internal error text never reaches the client

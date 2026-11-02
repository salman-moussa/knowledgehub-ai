"""POST /api/search keyword and hybrid modes on the test database (Lab 06, Prompt F.1). No network."""

from collections.abc import Iterator
from functools import partial
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.search import get_embedder
from app.db import get_db
from app.main import app
from app.models import Chunk, Document
from app.services.retrieval import vector

pytestmark = pytest.mark.db

DIM = 768


def axis(position: int) -> list[float]:
    vec = [0.0] * DIM
    vec[position] = 1.0
    return vec


def query_embedder(texts: list[str]) -> list[list[float]]:
    """Every query has similarity 0.8 to axis 0 and 0.6 to axis 1."""
    return [[0.8, 0.6] + [0.0] * (DIM - 2) for _ in texts]


@pytest.fixture
def kb_products(db_session: Session) -> UUID:
    return db_session.execute(text("SELECT id FROM knowledge_bases WHERE name = 'Products'")).scalar_one()


@pytest.fixture
def chunks(db_session: Session, kb_products: UUID) -> dict[str, int]:
    """The TL-55 calibration page (keyword match) and an HX-200 page that vector search puts first."""
    ids = {}
    for name, filename, page, content, vec in [
        ("calibration", "TL-55_torque_wrench_manual.pdf", 8,
         "8.1 Calibration interval. Calibrate the TL-55 every 12 months or 5,000 cycles.", axis(1)),
        ("hx_schedule", "HX-200_respirator_manual.pdf", 12,
         "9. Maintenance schedule. Replace the cartridges every 40 hours of use.", axis(0)),
    ]:
        doc = Document(kb_id=kb_products, filename=filename, mime_type="application/pdf", sha256=filename,
                       status="indexed")
        db_session.add(doc)
        db_session.flush()
        chunk = Chunk(document_id=doc.id, kb_id=kb_products, chunk_index=0, content=content, token_count=20,
                      page_start=page, page_end=page, embedding=vec)
        db_session.add(chunk)
        db_session.flush()
        ids[name] = chunk.id
    return ids


@pytest.fixture
def api(db_session: Session, monkeypatch: pytest.MonkeyPatch, fake_user, kb_products: UUID) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db_session
    fake_user([kb_products])
    app.dependency_overrides[get_embedder] = lambda: query_embedder
    # hybrid.search() calls vector.search() without an embedder argument: give it the fake one
    monkeypatch.setattr(vector, "search", partial(vector.search, embed=query_embedder))
    yield TestClient(app)
    app.dependency_overrides.clear()


def body(kb_id: UUID, **overrides: object) -> dict[str, object]:
    return {"query": "TL-55 calibration interval", "kb_id": str(kb_id), "top_k": 5, **overrides}


def test_keyword_mode_finds_part_number(api: TestClient, kb_products: UUID, chunks: dict[str, int]) -> None:
    resp = api.post("/api/search", json=body(kb_products, mode="keyword"))
    assert resp.status_code == 200
    first = resp.json()["results"][0]
    assert (first["filename"], first["page_start"], first["rank"]) == ("TL-55_torque_wrench_manual.pdf", 8, 1)
    assert (first["keyword_rank"], first["vector_rank"]) == (1, None)


def test_hybrid_mode_returns_rank_fields(api: TestClient, kb_products: UUID, chunks: dict[str, int]) -> None:
    resp = api.post("/api/search", json=body(kb_products, mode="hybrid", w_keyword=1.5))
    assert resp.status_code == 200
    results = {r["chunk_id"]: r for r in resp.json()["results"]}
    assert all(r["vector_rank"] is not None or r["keyword_rank"] is not None for r in results.values())
    calibration = results[chunks["calibration"]]
    assert (calibration["rank"], calibration["keyword_rank"], calibration["vector_rank"]) == (1, 1, 2)
    assert calibration["vector_score"] == pytest.approx(0.6, abs=1e-6)


def test_unknown_mode_is_422(api: TestClient, kb_products: UUID) -> None:
    assert api.post("/api/search", json=body(kb_products, mode="fuzzy")).status_code == 422


def test_filters_rejected_outside_vector_mode(api: TestClient, kb_products: UUID) -> None:
    for mode in ("keyword", "hybrid"):
        resp = api.post("/api/search", json=body(kb_products, mode=mode, filters={"filenames": ["a.pdf"]}))
        assert resp.status_code == 400
        assert resp.json() == {
            "detail": {"code": "filters_not_supported", "message": "Filters are only supported in vector mode."}
        }


def test_candidate_k_out_of_range_is_422(api: TestClient, kb_products: UUID, chunks: dict[str, int]) -> None:
    statuses = [api.post("/api/search", json=body(kb_products, mode="hybrid", candidate_k=k)).status_code
                for k in (9, 51, 50)]
    assert statuses == [422, 422, 200]

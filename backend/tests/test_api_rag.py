"""POST /api/rag/answer with rag.answer() replaced and a fake database session (Lab 05, step 3). No DB, no network."""

import re
from collections.abc import Iterator
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import get_db
from app.main import app
from app.schemas import Citation
from app.services import rag
from app.services.llm import ChatResult, LLMService, Usage
from app.services.retrieval.context import BuiltContext, ContextSource

KB_ID = uuid4()
QUESTION = "How many unused annual leave days can I carry over to next year?"
ANSWER = "You can carry over up to 5 unused days [1]. They must be used by 31 March [1][2]."


class FakeDB:
    """Only what the endpoint uses: db.get(KnowledgeBase, id) finds KB_ID and nothing else."""

    def get(self, model: object, ident: UUID) -> object | None:
        return object() if ident == KB_ID else None


@pytest.fixture
def answer_calls(make_hit, monkeypatch: pytest.MonkeyPatch, fake_user) -> Iterator[list[dict[str, object]]]:
    hits = [make_hit(212, "employee_handbook_v3.pdf", 18, section="7.4 Carry-over", score=0.74),
            make_hit(418, "leave_policy_2026.docx", None, section="3.4 Carry-over", score=0.69)]
    sources = [ContextSource(n=1, hit=hits[0]), ContextSource(n=2, hit=hits[1])]
    context = BuiltContext(text="[1] ...", sources=sources, token_count=120, skipped_duplicates=1, skipped_budget=0)
    citations = [
        Citation(n=s.n, document_id=s.hit.document_id, filename=s.hit.filename, page_start=s.hit.page_start,
                 page_end=s.hit.page_end, chunk_id=s.hit.chunk_id, snippet=s.hit.content)
        for s in sources
    ]
    calls: list[dict[str, object]] = []

    def fake_answer(db: object, llm: LLMService, question: str, kb_id: UUID,
                    history: list[dict[str, str]] | None = None, *, allowed_kb_ids: list[UUID] | None = None,
                    top_k: int | None = None) -> rag.RagOutcome:
        calls.append({"question": question, "kb_id": kb_id, "top_k": top_k})
        return rag.RagOutcome(
            prepared=rag.Prepared(hits, context, [], None),
            final=rag.Final(ANSWER, citations, False, "answered", []),
            result=ChatResult(reply=ANSWER, usage=Usage(2214, 44, 2258), model="course-chat", latency_ms=5,
                              cost_usd=0.000239),
        )

    monkeypatch.setattr(rag, "answer", fake_answer)
    fake_user([KB_ID])
    app.dependency_overrides[get_db] = lambda: FakeDB()
    yield calls
    app.dependency_overrides.pop(get_db, None)


def test_rag_answer_endpoint_returns_citations(client: TestClient, answer_calls) -> None:
    response = client.post("/api/rag/answer", json={"question": QUESTION, "kb_id": str(KB_ID), "top_k": 4})

    assert response.status_code == 200
    body = response.json()
    assert answer_calls == [{"question": QUESTION, "kb_id": KB_ID, "top_k": 4}]
    assert body["answer"] == ANSWER
    assert body["abstained"] is False
    assert body["reason"] == "answered"
    assert body["usage"] == {"prompt_tokens": 2214, "completion_tokens": 44, "total_tokens": 2258}
    assert body["cost_usd"] == 0.000239
    assert isinstance(body["latency_ms"], int)
    fields = {"n", "document_id", "filename", "page_start", "page_end", "chunk_id", "snippet"}
    assert set(body["citations"][0]) == fields
    assert body["citations"][1]["page_start"] is None
    markers = {int(n) for n in re.findall(r"\[(\d{1,2})\]", body["answer"])}
    assert markers == {c["n"] for c in body["citations"]}  # every [n] has a citation
    assert "debug" not in body  # not requested


def test_debug_hidden_outside_development(client: TestClient, answer_calls, monkeypatch: pytest.MonkeyPatch) -> None:
    request = {"question": QUESTION, "kb_id": str(KB_ID), "debug": True}

    monkeypatch.setattr(get_settings(), "app_env", "development")
    debug = client.post("/api/rag/answer", json=request).json()["debug"]
    assert debug["context_sources"] == [1, 2]
    assert debug["skipped_duplicates"] == 1
    assert [h["chunk_id"] for h in debug["hits"]] == [212, 418]
    assert {"hits", "context_sources", "context_tokens", "skipped_duplicates", "skipped_budget"} <= set(debug)

    monkeypatch.setattr(get_settings(), "app_env", "production")
    body = client.post("/api/rag/answer", json=request).json()
    assert body["answer"] == ANSWER
    assert "debug" not in body

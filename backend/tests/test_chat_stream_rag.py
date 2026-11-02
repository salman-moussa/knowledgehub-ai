"""POST /api/chat/stream in RAG mode (with kb_id): tokens, one citations event, one done event (Prompt F.2).

rag.prepare is replaced, so there is no database and no embedding call; the FakeLLM streams the answer.
"""

from uuid import UUID, uuid4

import pytest

from app.services import rag
from app.services.retrieval.context import BuiltContext, ContextSource
from tests.test_chat_stream import parse_sse

KB_ID = uuid4()
QUESTION = "How long is the TL-55 warranty?"
REQUEST = {"messages": [{"role": "user", "content": QUESTION}], "kb_id": str(KB_ID)}


@pytest.fixture
def prepared(make_hit, monkeypatch: pytest.MonkeyPatch, fake_user) -> list[rag.Prepared]:
    """Replace rag.prepare. The test may put an abstaining Prepared in the returned list before sending."""
    hit = make_hit(401, "warranty_and_returns_policy.pdf", 2, section="2.1 Warranty periods", score=0.71,
                   content="2.1 Warranty periods. Hand tools, including the TL-55, carry a 24-month warranty.")
    context = BuiltContext(text="[1] ...", sources=[ContextSource(n=1, hit=hit)], token_count=40,
                           skipped_duplicates=0, skipped_budget=0)
    ready = [rag.Prepared([hit], context, [{"role": "system", "content": "rules"}, {"role": "user", "content": "q"}],
                          None)]

    def fake_prepare(db: object, question: str, kb_id: UUID, top_k: int | None = None, *,
                     allowed_kb_ids: list[UUID] | None = None) -> rag.Prepared:
        assert question == QUESTION and kb_id == KB_ID
        return ready[0]

    monkeypatch.setattr(rag, "prepare", fake_prepare)
    fake_user([KB_ID])  # RAG mode needs a signed-in user (Session 9)
    return ready


def test_rag_stream_emits_citations_then_done(client, fake_llm, prepared) -> None:
    fake_llm.tokens = ["TL-55 torque wrenches have a 24-month warranty ", "[", "1]."]

    events = parse_sse(client.post("/api/chat/stream", json=REQUEST).text)

    names = [name for name, _ in events]
    # Tokens, then one citations and one done event. Since Session 10 (P2) the tokens are grouped by sentence.
    assert names[-2:] == ["citations", "done"] and set(names[:-2]) == {"token"}
    assert "".join(data["text"] for name, data in events if name == "token") == (
        "TL-55 torque wrenches have a 24-month warranty [1].")
    [citation] = events[-2][1]["citations"]
    assert citation["n"] == 1
    assert citation["filename"] == "warranty_and_returns_policy.pdf"
    assert citation["page_start"] == 2
    assert citation["chunk_id"] == 401
    assert len(citation["snippet"]) <= 200
    assert fake_llm.temperatures == [0.0]
    assert fake_llm.calls == [prepared[0].messages]


def test_rag_stream_abstains_without_model_call(client, fake_llm, prepared) -> None:
    prepared[0] = rag.Prepared([], None, [], "low_score")

    events = parse_sse(client.post("/api/chat/stream", json=REQUEST).text)

    assert events == [
        ("token", {"text": "I could not find this in the selected knowledge base."}),
        ("citations", {"citations": []}),
        ("done", {"usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}, "finish_reason": "stop",
                  "abstained": True, "answer": "I could not find this in the selected knowledge base."}),
    ]
    assert fake_llm.calls == []


def test_rag_stream_done_carries_validated_answer(client, fake_llm, prepared) -> None:
    fake_llm.tokens = ["The warranty is 24 months [1]", " and it starts at delivery [4]."]

    events = parse_sse(client.post("/api/chat/stream", json=REQUEST).text)

    done = events[-1]
    assert done[0] == "done"
    assert done[1]["answer"] == "The warranty is 24 months [1] and it starts at delivery."  # [4] was never sent
    assert done[1]["abstained"] is False
    assert done[1]["finish_reason"] == "stop"
    assert done[1]["usage"] == {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20}
    assert [c["n"] for c in events[-2][1]["citations"]] == [1]

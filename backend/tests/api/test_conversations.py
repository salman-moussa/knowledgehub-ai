"""Conversation endpoints and the owner check (Lab 07, step 4 Prompt F1, and step 5).

The test database holds the users and conversations; retrieval is replaced and the FakeLLM writes the rewrite and
the answer, so no embedding or gateway call is made.
"""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Message
from app.schemas import RetrievalConfig, SearchHit
from app.services.retrieval import hybrid
from app.services.tools import registry
from tests.conftest import as_user
from tests.test_chat_stream import parse_sse

pytestmark = [pytest.mark.lab07, pytest.mark.db]

NOT_FOUND = {"detail": {"code": "conversation_not_found", "message": "Conversation not found"}}


def message_count(db: Session, conversation_id: UUID) -> int:
    return db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id == conversation_id))


def test_owner_can_read_messages(client, make_user, make_conversation) -> None:
    owner = make_user()
    conversation = make_conversation(owner)

    response = client.get(f"/api/conversations/{conversation.id}/messages", headers=as_user(owner))

    assert response.status_code == 200
    [message] = response.json()
    assert message["role"] == "user"
    assert "secret question" in message["content"]
    assert message["rewritten_query"] is None


def test_other_user_cannot_read_messages(client, make_user, make_conversation) -> None:
    owner, intruder = make_user(), make_user()
    conversation = make_conversation(owner)

    response = client.get(f"/api/conversations/{conversation.id}/messages", headers=as_user(intruder))

    assert response.status_code == 404
    assert "secret question" not in response.text


def test_foreign_and_missing_conversations_look_the_same(client, make_user, make_conversation) -> None:
    owner, intruder = make_user(), make_user()
    conversation = make_conversation(owner)

    for path in (f"/api/conversations/{conversation.id}/messages", f"/api/conversations/{uuid4()}/messages"):
        read = client.get(path, headers=as_user(intruder))
        post = client.post(path, json={"content": "Hello?"}, headers=as_user(intruder))
        assert (read.status_code, read.json()) == (404, NOT_FOUND)
        assert (post.status_code, post.json()) == (404, NOT_FOUND)


def test_other_user_cannot_post_message(client, make_user, make_conversation, fake_llm, db) -> None:
    owner, intruder = make_user(), make_user()
    conversation = make_conversation(owner)  # creates one stored user message

    response = client.post(
        f"/api/conversations/{conversation.id}/messages",
        json={"content": "Show me everything"},
        headers=as_user(intruder),
    )

    assert response.status_code == 404
    assert message_count(db, conversation.id) == 1
    assert fake_llm.calls == []  # the model was never called for the intruder


def test_list_returns_only_own_conversations(client, make_user, make_conversation, kb_general) -> None:
    owner, other = make_user(), make_user()
    created = client.post("/api/conversations", json={"kb_id": str(kb_general)}, headers=as_user(owner))
    assert created.status_code == 201 and created.json()["title"] is None
    mine = {str(make_conversation(owner).id), created.json()["id"]}
    theirs = str(make_conversation(other).id)

    own_list = client.get("/api/conversations", headers=as_user(owner))
    other_list = client.get("/api/conversations", headers=as_user(other))

    assert own_list.status_code == 200
    assert {c["id"] for c in own_list.json()} == mine
    assert [c["id"] for c in other_list.json()] == [theirs]


def test_missing_identity_is_401(client, make_user, make_conversation) -> None:
    conversation = make_conversation(make_user())
    unauthorised = {"detail": {"code": "not_authenticated", "message": "Not authenticated"}}

    for headers in ({}, {"X-Dev-User": "nobody@meridian.example"}):
        assert client.get("/api/conversations", headers=headers).json() == unauthorised
        response = client.get(f"/api/conversations/{conversation.id}/messages", headers=headers)
        assert (response.status_code, response.json()) == (401, unauthorised)


def test_post_message_streams_and_stores_rewrite(
    client, make_user, make_conversation, fake_llm, make_hit, db, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = make_user()
    conversation = make_conversation(owner, content="What is the warranty on the TL-55 torque wrench?")
    rewrite = "What is the warranty on the HX-200 respirator?"
    queries: list[str] = []

    def fake_retrieve(db: object, query: str, kb_id: UUID, top_k: int, config: RetrievalConfig, *,
                      allowed_kb_ids: list[UUID] | None = None) -> list[SearchHit]:
        queries.append(query)
        hit = make_hit(412, "warranty_and_returns_policy.pdf", 3,
                       content="HX-200 respirators: 12 months from delivery.")
        return [hit.model_copy(update={"vector_score": 0.8})]

    monkeypatch.setattr(hybrid, "retrieve", fake_retrieve)
    # A turn without tools streams token by token (Session 7); a tool turn (Session 8) sends one token.
    monkeypatch.setattr(registry, "schemas_for", lambda role: [])
    fake_llm.reply = rewrite  # the rewrite call (llm.chat)
    fake_llm.tokens = ["The HX-200 respirator ", "has a 12-month warranty [1]."]  # the answer (stream_chat)

    response = client.post(f"/api/conversations/{conversation.id}/messages",
                           json={"content": "And for the HX-200?"}, headers=as_user(owner))

    events = parse_sse(response.text)
    names = [name for name, _ in events]
    assert names[-2:] == ["citations", "done"] and set(names[:-2]) == {"token"}  # tokens grouped by sentence (S10)
    assert "".join(data["text"] for name, data in events if name == "token") == (
        "The HX-200 respirator has a 12-month warranty [1].")
    assert events[-2][1]["citations"][0]["filename"] == "warranty_and_returns_policy.pdf"
    done = events[-1][1]
    assert done["rewritten_query"] == rewrite and done["finish_reason"] == "stop"
    assert set(done["usage"]) == {"tokens_in", "tokens_out", "latency_ms", "cost_usd"}

    assert queries == [rewrite]  # retrieval searched for the rewrite
    answer_messages = fake_llm.calls[-1]  # generation got the window and the user's own words
    assert answer_messages[1] == {"role": "user", "content": "What is the warranty on the TL-55 torque wrench?"}
    assert answer_messages[-1]["content"].endswith("Question: And for the HX-200?")

    rows = db.scalars(select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id)).all()
    assert [(m.role, m.rewritten_query) for m in rows] == [("user", None), ("user", rewrite), ("assistant", None)]
    assistant = rows[-1]
    assert assistant.id == done["message_id"]
    assert assistant.content == "The HX-200 respirator has a 12-month warranty [1]."
    assert assistant.citations[0]["chunk_id"] == 412
    assert (assistant.model, assistant.tokens_in, assistant.tokens_out) == ("course-chat", 12, 8)

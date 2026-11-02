"""Knowledge base access through the API (Lab 09 step 2b): search, RAG answer, KB list and conversations.

Real test database with the seed accounts; fake embeddings and the FakeLLM, so no gateway call.
"""

import pytest

from app.models import Conversation, Message
from app.services.retrieval import hybrid
from app.services.tools import registry
from tests.conftest import as_user

pytestmark = pytest.mark.db

FORBIDDEN = {"detail": {"code": "kb_forbidden", "message": "You do not have access to this knowledge base."}}
VPN_TEXT = "VPN setup: connect to the VPN gateway vpn-gw.meridian.example with your MFA code."


def search(client, user, kb_id, query: str = "VPN server address"):
    body = {"query": query, "kb_id": str(kb_id), "mode": "hybrid", "top_k": 3}
    return client.post("/api/search", json=body, headers=as_user(user))


@pytest.mark.parametrize("user_key", ["employee", "editor"])
def test_employee_search_it_403(client, db, users, kbs, indexed_doc, user_key) -> None:
    indexed_doc("IT-Restricted", text=VPN_TEXT, filename="vpn_setup_guide.txt")
    response = search(client, users[user_key], kbs["IT-Restricted"].id)
    assert (response.status_code, response.json()) == (403, FORBIDDEN)


def test_it_employee_search_it_200(client, db, users, kbs, indexed_doc) -> None:
    indexed_doc("IT-Restricted", text=VPN_TEXT, filename="vpn_setup_guide.txt")
    response = search(client, users["it_employee"], kbs["IT-Restricted"].id)
    assert response.status_code == 200
    results = response.json()["results"]
    assert results and {r["filename"] for r in results} == {"vpn_setup_guide.txt"}
    assert {r["kb_id"] for r in results} == {str(kbs["IT-Restricted"].id)}


def test_kbs_list_only_allowed(client, db, users) -> None:
    names = {key: [kb["name"] for kb in client.get("/api/kbs", headers=as_user(users[key])).json()]
             for key in ("employee", "it_employee")}
    assert names["employee"] == ["General", "Operations", "Products"]
    assert names["it_employee"] == ["General", "IT-Restricted", "Operations", "Products"]


def test_rag_answer_it_403(client, db, users, kbs, indexed_doc, fake_llm) -> None:
    indexed_doc("IT-Restricted", text=VPN_TEXT, filename="vpn_setup_guide.txt")
    response = client.post("/api/rag/answer", headers=as_user(users["employee"]),
                           json={"question": "Which VPN server do I use?", "kb_id": str(kbs["IT-Restricted"].id)})
    assert (response.status_code, response.json()) == (403, FORBIDDEN)
    assert fake_llm.calls == []


def test_conversation_create_it_403(client, db, users, kbs) -> None:
    response = client.post("/api/conversations", json={"kb_id": str(kbs["IT-Restricted"].id)},
                           headers=as_user(users["employee"]))
    assert (response.status_code, response.json()) == (403, FORBIDDEN)
    assert db.query(Conversation).filter_by(user_id=users["employee"].id).count() == 0


def test_message_uses_stored_kb(client, db, users, kbs, make_conversation, monkeypatch: pytest.MonkeyPatch) -> None:
    employee = users["employee"]
    conversation = make_conversation(employee, kb_id=kbs["General"].id)
    calls: list[dict[str, object]] = []

    def spy(db_, query, kb_id, top_k, config, *, allowed_kb_ids):
        calls.append({"kb_id": kb_id, "allowed_kb_ids": set(allowed_kb_ids)})
        return []

    monkeypatch.setattr(hybrid, "retrieve", spy)
    monkeypatch.setattr(registry, "schemas_for", lambda role: [])
    path = f"/api/conversations/{conversation.id}/messages"

    # The body cannot choose another knowledge base: unknown fields are rejected (MessageIn forbids extras).
    smuggled = {"content": "Which VPN server do I use?", "kb_id": str(kbs["IT-Restricted"].id)}
    assert client.post(path, json=smuggled, headers=as_user(employee)).status_code == 422

    response = client.post(path, json={"content": "Which VPN server do I use?"}, headers=as_user(employee))
    assert response.status_code == 200
    assert calls == [{"kb_id": kbs["General"].id,
                      "allowed_kb_ids": {kbs[name].id for name in ("General", "Products", "Operations")}}]


def test_message_403_when_kb_no_longer_allowed(client, db, users, kbs, make_conversation, fake_llm) -> None:
    # An IT conversation from the time this employee still had access (rights removed since): no new answer.
    employee = users["employee"]
    conversation = make_conversation(employee, kb_id=kbs["IT-Restricted"].id)
    before = db.query(Message).filter_by(conversation_id=conversation.id).count()

    response = client.post(f"/api/conversations/{conversation.id}/messages",
                           json={"content": "And the backup server?"}, headers=as_user(employee))

    assert (response.status_code, response.json()) == (403, FORBIDDEN)
    assert db.query(Message).filter_by(conversation_id=conversation.id).count() == before
    assert fake_llm.calls == []

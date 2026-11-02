"""API permission matrix (Lab 09 Standard level, written with Prompt F.3): every role against every endpoint group.

Rules: employees read General, Products and Operations; IT-Restricted is admin or department IT. Upload, delete and
reindex need editor or admin AND KB access. KB access denied -> 403; a document in a KB the user cannot read -> 404;
a missing or invalid token -> 401. Fake embeddings and the FakeLLM: no gateway call.
"""

import base64
import json

import pytest

from tests.conftest import as_user

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("upload_dir", "background_db")]

USERS = ["admin", "editor", "employee", "employee2", "it_employee"]
KB_NAMES = ["General", "Products", "Operations", "IT-Restricted"]
READS_IT = {"admin", "it_employee"}


def can_read(user: str, kb: str) -> bool:
    return kb != "IT-Restricted" or user in READS_IT


SEARCH_CASES = [(u, kb, 200 if can_read(u, kb) else 403) for u in USERS for kb in KB_NAMES]


@pytest.mark.parametrize(("user", "kb", "expected"), SEARCH_CASES,
                         ids=[f"{u}-search-{kb}-{e}" for u, kb, e in SEARCH_CASES])
def test_search(client, db, users, kbs, indexed_doc, user, kb, expected) -> None:
    for name in KB_NAMES:
        indexed_doc(name, text=f"Setup guide for the {name} team.\n\nThe {name} setup checklist.")
    response = client.post("/api/search", headers=as_user(users[user]),
                           json={"query": "setup guide", "kb_id": str(kbs[kb].id), "mode": "hybrid", "top_k": 10})
    assert response.status_code == expected
    body = response.json()
    if expected == 200:
        assert body["results"] and {hit["kb_id"] for hit in body["results"]} == {str(kbs[kb].id)}
    else:
        assert "results" not in body  # nothing from the forbidden KB in the body


RAG_CASES = [(u, "IT-Restricted", 200 if u in READS_IT else 403) for u in USERS]


@pytest.mark.parametrize(("user", "kb", "expected"), RAG_CASES,
                         ids=[f"{u}-rag-{kb}-{e}" for u, kb, e in RAG_CASES])
def test_rag_answer(client, db, users, kbs, indexed_doc, fake_llm, user, kb, expected) -> None:
    indexed_doc(kb, text="VPN setup: connect to the VPN gateway with your MFA code.")
    response = client.post("/api/rag/answer", headers=as_user(users[user]),
                           json={"question": "How do I set up the VPN?", "kb_id": str(kbs[kb].id)})
    assert response.status_code == expected


@pytest.mark.parametrize("user", USERS, ids=[f"{u}-kbs" for u in USERS])
def test_kb_list_names(client, db, users, user) -> None:
    names = [kb["name"] for kb in client.get("/api/kbs", headers=as_user(users[user])).json()]
    expected = sorted(kb for kb in KB_NAMES if can_read(user, kb))
    assert names == expected


DOC_LIST_CASES = [("employee", "IT-Restricted", 403), ("it_employee", "IT-Restricted", 200),
                  ("editor", "Operations", 200), ("employee2", "General", 200)]


@pytest.mark.parametrize(("user", "kb", "expected"), DOC_LIST_CASES,
                         ids=[f"{u}-documents-{kb}-{e}" for u, kb, e in DOC_LIST_CASES])
def test_document_list(client, db, users, kbs, user, kb, expected) -> None:
    response = client.get(f"/api/kbs/{kbs[kb].id}/documents", headers=as_user(users[user]))
    assert response.status_code == expected


UPLOAD_CASES = [("admin", "IT-Restricted", 202), ("editor", "Operations", 202), ("editor", "IT-Restricted", 403),
                ("employee", "General", 403), ("it_employee", "IT-Restricted", 403)]


@pytest.mark.parametrize(("user", "kb", "expected"), UPLOAD_CASES,
                         ids=[f"{u}-upload-{kb}-{e}" for u, kb, e in UPLOAD_CASES])
def test_upload(client, db, users, kbs, user, kb, expected) -> None:
    data = f"Synthetic note for {user} in {kb}.".encode()
    response = client.post(f"/api/kbs/{kbs[kb].id}/documents", headers=as_user(users[user]),
                           files={"file": ("note.txt", data, "text/plain")})
    assert response.status_code == expected


DELETE_CASES = [("admin", "IT-Restricted", 204), ("editor", "Operations", 204), ("editor", "IT-Restricted", 404),
                ("employee", "General", 403), ("it_employee", "IT-Restricted", 403)]


@pytest.mark.parametrize(("user", "kb", "expected"), DELETE_CASES,
                         ids=[f"{u}-delete-{kb}-{e}" for u, kb, e in DELETE_CASES])
def test_delete(client, db, users, indexed_doc, user, kb, expected) -> None:
    doc = indexed_doc(kb)
    response = client.delete(f"/api/documents/{doc.id}", headers=as_user(users[user]))
    assert response.status_code == expected


REINDEX_CASES = [("admin", "IT-Restricted", 202), ("editor", "Operations", 202), ("editor", "IT-Restricted", 404),
                 ("employee", "Operations", 403), ("it_employee", "IT-Restricted", 403)]


@pytest.mark.parametrize(("user", "kb", "expected"), REINDEX_CASES,
                         ids=[f"{u}-reindex-{kb}-{e}" for u, kb, e in REINDEX_CASES])
def test_reindex(client, db, users, indexed_doc, user, kb, expected) -> None:
    doc = indexed_doc(kb)
    response = client.post(f"/api/documents/{doc.id}/reindex", headers=as_user(users[user]))
    assert response.status_code == expected


CONVERSATION_CASES = [("employee", "IT-Restricted", 403), ("editor", "IT-Restricted", 403),
                      ("it_employee", "IT-Restricted", 201), ("admin", "IT-Restricted", 201),
                      ("employee2", "General", 201)]


@pytest.mark.parametrize(("user", "kb", "expected"), CONVERSATION_CASES,
                         ids=[f"{u}-conversation-{kb}-{e}" for u, kb, e in CONVERSATION_CASES])
def test_conversation_create(client, db, users, kbs, user, kb, expected) -> None:
    response = client.post("/api/conversations", headers=as_user(users[user]), json={"kb_id": str(kbs[kb].id)})
    assert response.status_code == expected


def _b64(data: dict[str, object]) -> str:
    return base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode()).rstrip(b"=").decode()


def bad_headers(kind: str, users) -> dict[str, str]:
    """The Access Audit A5 tokens: none, a payload edited without re-signing, and "alg": "none"."""
    if kind == "no-token":
        return {}
    header, payload, signature = as_user(users["employee"])["Authorization"].removeprefix("Bearer ").split(".")
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    claims["sub"] = str(users["it_employee"].id)
    if kind == "edited-payload":
        return {"Authorization": f"Bearer {header}.{_b64(claims)}.{signature}"}
    return {"Authorization": f"Bearer {_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64(claims)}."}


@pytest.mark.parametrize("kind", ["no-token", "edited-payload", "alg-none"],
                         ids=[f"{k}-search-IT-401" for k in ("no-token", "edited-payload", "alg-none")])
def test_bad_token_is_401(client, db, users, kbs, kind) -> None:
    response = client.post("/api/search", headers=bad_headers(kind, users),
                           json={"query": "VPN", "kb_id": str(kbs["IT-Restricted"].id), "mode": "keyword"})
    assert response.status_code == 401

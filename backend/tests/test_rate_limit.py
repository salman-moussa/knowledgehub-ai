"""P3: per-user rate limit on the chat endpoints (Lab 10, step 8). RATE_LIMIT_CHAT is 20/minute.

The provided autouse fixture reset_limiter (conftest.py) empties the in-memory counters before every test.
Plain chat on /api/chat/stream needs no knowledge base, so the requests are cheap; with a token they are counted
for that user. The FakeLLM answers, so nothing leaves the machine.
"""

from uuid import uuid4

import pytest
from starlette.requests import Request

from app.services.retrieval import hybrid
from app.services.security.ratelimit import user_or_ip
from tests.conftest import as_user

pytestmark = pytest.mark.db

PING = {"messages": [{"role": "user", "content": "ping"}]}


def send_chat(client, headers: dict[str, str], times: int) -> list[int]:
    return [client.post("/api/chat/stream", json=PING, headers=headers).status_code for _ in range(times)]


def test_21st_request_429(client, db, make_user) -> None:
    headers = as_user(make_user())

    codes = send_chat(client, headers, 21)

    assert codes[:20] == [200] * 20
    assert codes[20] == 429
    response = client.post("/api/chat/stream", json=PING, headers=headers)
    assert response.json() == {
        "detail": {"code": "rate_limited", "message": "Too many requests. Try again in a minute."}
    }
    assert response.headers["retry-after"] == "60"


def test_users_have_separate_buckets(client, db, make_user) -> None:
    first, second = as_user(make_user()), as_user(make_user())

    assert send_chat(client, first, 20) == [200] * 20
    assert send_chat(client, second, 1) == [200]  # someone else's burst does not block this user
    assert send_chat(client, first, 1) == [429]


def test_unauthenticated_is_401(client, db) -> None:
    rag_request = {**PING, "kb_id": str(uuid4())}  # RAG mode needs a login

    codes = [client.post("/api/chat/stream", json=rag_request).status_code for _ in range(25)]

    assert codes == [401] * 25  # the login check runs before the limit, so it is never a 429
    # Without a valid token the key falls back to the client address
    for headers in ([], [(b"authorization", b"Bearer not-a-token")]):
        request = Request({"type": "http", "method": "POST", "path": "/api/chat/stream", "headers": headers,
                           "client": ("10.0.0.7", 51000)})
        assert user_or_ip(request) == "ip:10.0.0.7"


def test_conversation_messages_share_bucket(client, db, make_user, make_conversation, monkeypatch) -> None:
    monkeypatch.setattr(hybrid, "retrieve", lambda *args, **kwargs: [])  # no database search, if the limit is missing
    user = make_user()
    conversation = make_conversation(user)
    headers = as_user(user)

    assert send_chat(client, headers, 20) == [200] * 20
    response = client.post(f"/api/conversations/{conversation.id}/messages", json={"content": "ping"},
                           headers=headers)

    assert response.status_code == 429  # one bucket per user for both chat endpoints

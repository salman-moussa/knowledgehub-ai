"""The contract for POST /api/chat. These tests define Lab 01."""


def user(content: str) -> dict[str, str]:
    return {"role": "user", "content": content}


def test_chat_returns_reply_and_usage(client, fake_llm):
    fake_llm.reply = "Leave requests go through the HR portal."
    response = client.post("/api/chat", json={"messages": [user("How do I request leave?")]})

    assert response.status_code == 200
    body = response.json()
    assert body["reply"] == "Leave requests go through the HR portal."
    assert body["usage"] == {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20}


def test_rejects_more_than_30_messages(client, fake_llm):
    response = client.post("/api/chat", json={"messages": [user("Hi")] * 31})

    assert response.status_code == 422
    assert fake_llm.calls == []


def test_rejects_message_over_8000_chars(client, fake_llm):
    response = client.post("/api/chat", json={"messages": [user("x" * 8001)]})

    assert response.status_code == 422
    assert fake_llm.calls == []


def test_rejects_empty_message_list(client, fake_llm):
    response = client.post("/api/chat", json={"messages": []})

    assert response.status_code == 422
    assert fake_llm.calls == []


def test_last_message_must_be_user(client, fake_llm):
    body = {
        "messages": [
            {"role": "user", "content": "What is the returns policy?"},
            {"role": "assistant", "content": "Returns are accepted within 30 days."},
        ]
    }
    response = client.post("/api/chat", json=body)

    assert response.status_code == 422
    assert "last message" in response.text
    assert fake_llm.calls == []

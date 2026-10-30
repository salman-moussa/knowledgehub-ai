"""POST /api/chat/stream: token events, one final done or error event, validation before streaming."""

import json
from typing import Any

from app.services.llm import LLMTimeoutError

HELLO = {"messages": [{"role": "user", "content": "Say hello to the Lisbon team in one sentence."}]}


def parse_sse(body: str) -> list[tuple[str, Any]]:
    """Split an SSE body into events on blank lines and decode each JSON data field."""
    events: list[tuple[str, Any]] = []
    for block in body.replace("\r\n", "\n").split("\n\n"):
        name = "message"
        data_lines: list[str] = []
        for line in block.split("\n"):
            if not line or line.startswith(":"):
                continue
            field, _, value = line.partition(":")
            value = value.removeprefix(" ")
            if field == "event":
                name = value
            elif field == "data":
                data_lines.append(value)
        if data_lines:
            events.append((name, json.loads("\n".join(data_lines))))
    return events


def test_stream_returns_event_stream_content_type(client, fake_llm):
    response = client.post("/api/chat/stream", json=HELLO)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")


def test_stream_emits_tokens_in_order_then_done(client, fake_llm):
    fake_llm.tokens = ["Hello", " Lisbon", " team!"]
    response = client.post("/api/chat/stream", json=HELLO)

    events = parse_sse(response.text)
    assert [name for name, _ in events] == ["token", "token", "token", "done"]
    assert [data["text"] for name, data in events if name == "token"] == ["Hello", " Lisbon", " team!"]
    assert events[-1][1] == {
        "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20},
        "finish_reason": "stop",
    }


def test_stream_error_mid_stream_emits_error_and_no_done(client, fake_llm):
    fake_llm.tokens = ["The", " SH-9", " harness"]
    fake_llm.error = LLMTimeoutError()
    fake_llm.stream_error_at = 2
    response = client.post("/api/chat/stream", json=HELLO)

    assert response.status_code == 200
    events = parse_sse(response.text)
    assert [name for name, _ in events] == ["token", "token", "error"]
    assert events[-1][1] == {"code": "llm_timeout", "message": LLMTimeoutError.safe_message}
    assert "done" not in [name for name, _ in events]


def test_stream_validation_error_returns_422_json(client, fake_llm):
    body = {"messages": [{"role": "user", "content": "Hi"}] * 31}
    response = client.post("/api/chat/stream", json=body)

    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/json")
    assert "at most 30 items" in response.text
    assert fake_llm.calls == []


def test_stream_token_with_newline_stays_one_event(client, fake_llm):
    fake_llm.tokens = ["line one\nline two"]
    response = client.post("/api/chat/stream", json=HELLO)

    events = parse_sse(response.text)
    assert events[0] == ("token", {"text": "line one\nline two"})
    assert [name for name, _ in events] == ["token", "done"]


def test_stream_prepends_system_prompt(client, fake_llm):
    client.post("/api/chat/stream", json=HELLO)

    sent = fake_llm.calls[0]
    assert sent[0]["role"] == "system"
    assert sent[1] == HELLO["messages"][0]

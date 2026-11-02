"""llm.chat(messages, tools=...) -> LLMResult (Session 8), through the real OpenAI SDK and a fake HTTP transport."""

import json

import httpx
import pytest
from openai import OpenAI

from app.services import llm
from app.services.llm import LLMResult, LLMService, ToolCall

ARGS = '{"sku": "HX-200", "warehouse": "Rotterdam"}'
TOOL = {"type": "function", "function": {"name": "get_stock_level", "parameters": {"type": "object"}}}


def completion(message: dict[str, object]) -> dict[str, object]:
    return {
        "id": "chatcmpl-1", "object": "chat.completion", "created": 0, "model": "course-chat",
        "choices": [{"index": 0, "message": {"role": "assistant", **message}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 30, "completion_tokens": 5, "total_tokens": 35},
    }


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    """Route llm.chat() to an LLMService whose HTTP client answers from `replies`; returns the request bodies."""
    bodies: list[dict[str, object]] = []
    replies = [
        completion({"content": None, "tool_calls": [{"id": "call_1", "type": "function", "function": {
            "name": "get_stock_level", "arguments": ARGS}}]}),
        completion({"content": "Rotterdam has 128 available."}),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=replies[len(bodies) - 1])

    client = OpenAI(base_url="http://gateway.invalid/v1", api_key="sk-test-not-real", max_retries=0,
                    http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    service = LLMService(client, model="course-chat")
    monkeypatch.setattr(llm, "get_llm", lambda: service)
    return bodies


def test_tool_calls_are_returned(gateway: list[dict[str, object]]) -> None:
    result = llm.chat([{"role": "user", "content": "HX-200 in Rotterdam?"}], tools=[TOOL])

    assert result == LLMResult(
        text=None,
        tool_calls=[ToolCall(id="call_1", name="get_stock_level", arguments=ARGS)],
        usage=llm.Usage(30, 5, 35),
    )
    assert gateway[0]["tools"] == [TOOL]


def test_empty_tools_list_is_not_sent(gateway: list[dict[str, object]]) -> None:
    llm.chat([{"role": "user", "content": "Hi"}], tools=[])
    result = llm.chat([{"role": "user", "content": "Hi"}])

    assert result.text == "Rotterdam has 128 available." and result.tool_calls == []
    assert all("tools" not in body for body in gateway)

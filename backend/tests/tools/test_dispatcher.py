"""The tool loop (Lab 08 step 4) with a scripted fake LLM: no gateway, no database, no network."""

import json
import logging
from dataclasses import replace
from typing import Any

import pytest

from app.services.llm import LLMResult, ToolCall
from app.services.tools import dispatcher, registry

pytestmark = pytest.mark.lab08

QUESTION = [{"role": "user", "content": "How many HX-200 respirators are in Rotterdam?"}]
STOCK_CALL = ToolCall(id="call_1", name="get_stock_level", arguments='{"sku": "HX-200", "warehouse": "Rotterdam"}')
STOCK_DATA = {"sku": "HX-200", "levels": [{"warehouse": "Rotterdam", "qty_available": 128}]}


def fake_stock_handler(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Replace get_stock_level with a fake that records its arguments and returns STOCK_DATA."""
    ran: list[Any] = []
    monkeypatch.setitem(
        registry.TOOLS, "get_stock_level",
        replace(registry.TOOLS["get_stock_level"], handler=lambda args, user: ran.append(args) or STOCK_DATA),
    )
    return ran


def tool_names(tools: list[dict[str, Any]] | None) -> list[str]:
    return [t["function"]["name"] for t in tools or []]


def test_answer_without_tools_uses_one_iteration(scripted_llm, role_user) -> None:
    scripted_llm.results = [LLMResult(text="Hello! How can I help?")]

    events = list(dispatcher.run(QUESTION, role_user(), chat=scripted_llm))

    assert events == [{"type": "final", "text": "Hello! How can I help?", "iterations": 1}]
    assert len(scripted_llm.calls) == 1


def test_tool_then_answer(scripted_llm, role_user, monkeypatch) -> None:
    ran = fake_stock_handler(monkeypatch)
    scripted_llm.results = [
        LLMResult(text=None, tool_calls=[STOCK_CALL]),
        LLMResult(text="Rotterdam has 128 HX-200 respirators available."),
    ]
    messages = list(QUESTION)

    events = list(dispatcher.run(messages, role_user(), chat=scripted_llm))

    assert events == [
        {"type": "tool_call", "id": "call_1", "name": "get_stock_level", "arguments": STOCK_CALL.arguments,
         "ok": True, "error": None, "iteration": 1},
        {"type": "final", "text": "Rotterdam has 128 HX-200 respirators available.", "iterations": 2},
    ]
    assert ran[0].sku == "HX-200"
    second = scripted_llm.calls[1]["messages"]
    assert second[:-2] == QUESTION
    assert second[-2] == {
        "role": "assistant", "content": None,
        "tool_calls": [{"id": "call_1", "type": "function",
                        "function": {"name": "get_stock_level", "arguments": STOCK_CALL.arguments}}],
    }
    assert second[-1]["role"] == "tool" and second[-1]["tool_call_id"] == "call_1"
    assert json.loads(second[-1]["content"]) == {"ok": True, "data": STOCK_DATA}
    assert messages == QUESTION  # the caller's list is not changed


def test_loop_stops_after_three_iterations(scripted_llm, role_user, monkeypatch, caplog) -> None:
    ran = fake_stock_handler(monkeypatch)
    scripted_llm.results = [LLMResult(text=None, tool_calls=[STOCK_CALL])]  # the model always asks for the tool
    caplog.set_level(logging.WARNING)

    events = list(dispatcher.run(QUESTION, role_user(), chat=scripted_llm))

    assert len(scripted_llm.calls) == dispatcher.MAX_TOOL_ITERATIONS == 3
    assert len(ran) == 2  # the third request for a tool is not executed
    assert [e["iteration"] for e in events if e["type"] == "tool_call"] == [1, 2]
    assert events[-1] == {"type": "final", "text": dispatcher.LIMIT_MESSAGE, "iterations": 3}
    assert any(r.getMessage() == "tool_loop_limit" for r in caplog.records)


def test_employee_tools_offered_to_model(scripted_llm, role_user) -> None:
    scripted_llm.results = [LLMResult(text="Which product do you mean?")]

    employee_events = list(dispatcher.run(QUESTION, role_user("employee"), chat=scripted_llm))
    editor_events = list(dispatcher.run(QUESTION, role_user("editor"), chat=scripted_llm))

    assert tool_names(scripted_llm.calls[0]["tools"]) == ["get_stock_level"]
    assert tool_names(scripted_llm.calls[1]["tools"]) == ["get_stock_level", "get_order_status", "track_shipment"]
    assert employee_events[-1]["type"] == editor_events[-1]["type"] == "final"


def test_denied_tool_result_goes_back_to_model(scripted_llm, role_user) -> None:
    # The model asks for a tool the employee was never offered (a bug or an injection): the registry refuses.
    scripted_llm.results = [
        LLMResult(tool_calls=[ToolCall(id="call_9", name="get_order_status", arguments='{"order_id": 10452}')]),
        LLMResult(text="I cannot access order data with your role."),
    ]

    events = list(dispatcher.run(QUESTION, role_user("employee"), chat=scripted_llm))

    assert events[0]["type"] == "tool_call"
    assert (events[0]["ok"], events[0]["error"]) == (False, "permission_denied")
    tool_message = scripted_llm.calls[1]["messages"][-1]
    assert tool_message["tool_call_id"] == "call_9"
    assert json.loads(tool_message["content"])["error"] == "permission_denied"
    assert events[-1] == {"type": "final", "text": "I cannot access order data with your role.", "iterations": 2}


@pytest.mark.db  # make_user stores the user in the test database
def test_employee_cannot_track_shipment(scripted_llm, make_user, monkeypatch) -> None:
    employee = make_user(role="employee")
    ran: list[Any] = []
    monkeypatch.setitem(
        registry.TOOLS, "track_shipment",
        replace(registry.TOOLS["track_shipment"], handler=lambda a, u: ran.append(a) or {}),
    )
    scripted_llm.results = [
        LLMResult(text=None, tool_calls=[ToolCall(id="c1", name="track_shipment", arguments='{"order_id": 10452}')]),
        LLMResult(text="I cannot access shipment data with your role."),
    ]
    events = list(dispatcher.run([{"role": "user", "content": "Where is order 10452?"}], employee, chat=scripted_llm))

    assert events[0]["error"] == "permission_denied"
    assert ran == []
    assert events[-1]["type"] == "final"

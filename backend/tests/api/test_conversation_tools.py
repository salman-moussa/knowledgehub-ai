"""Tool turns in a conversation (Session 8 wiring): tool_call events, stored tool_calls, role filtering.

Retrieval is replaced (no document matches), tool handlers are replaced (no inventory or shipping call) and the
FakeLLM scripts the tool calls, so no gateway, embedding or network call is made.
"""

from dataclasses import replace
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select

from app.models import Message
from app.services.llm import ToolCall
from app.services.retrieval import hybrid
from app.services.tools import registry
from tests.conftest import as_user
from tests.test_chat_stream import parse_sse

pytestmark = [pytest.mark.lab08, pytest.mark.db]

ORDER_CALL = ToolCall(id="call_1", name="get_order_status", arguments='{"order_id": 10452}')
TRACK_CALL = ToolCall(id="call_2", name="track_shipment", arguments='{"order_id": 10452}')


@pytest.fixture
def no_documents(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hybrid, "retrieve", lambda *args, **kwargs: [])


@pytest.fixture
def fake_order_tools(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace the order and shipment handlers; returns the names of the handlers that ran."""
    ran: list[str] = []

    def fake(name: str, data: dict[str, Any]) -> Any:
        return lambda args, user: ran.append(name) or data

    monkeypatch.setitem(registry.TOOLS, "get_order_status", replace(
        registry.TOOLS["get_order_status"], handler=fake("get_order_status", {"order_id": 10452, "status": "shipped"})))
    monkeypatch.setitem(registry.TOOLS, "track_shipment", replace(
        registry.TOOLS["track_shipment"], handler=fake("track_shipment", {"order_id": 10452, "shipments": []})))
    return ran


def ask(client: Any, user: Any, kb_id: UUID, question: str) -> tuple[str, list[tuple[str, Any]]]:
    created = client.post("/api/conversations", json={"kb_id": str(kb_id)}, headers=as_user(user))
    conversation_id = created.json()["id"]
    response = client.post(f"/api/conversations/{conversation_id}/messages", json={"content": question},
                           headers=as_user(user))
    return conversation_id, parse_sse(response.text)


def test_editor_turn_streams_tool_calls_and_stores_them(
    client, fake_llm, make_user, kb_general, db, no_documents, fake_order_tools
) -> None:
    editor = make_user(role="editor")
    fake_llm.tool_rounds = [[ORDER_CALL, TRACK_CALL]]
    fake_llm.reply = "Order 10452 has shipped and is in transit."

    conversation_id, events = ask(client, editor, kb_general, "When does order 10452 arrive?")

    assert [name for name, _ in events] == ["tool_call", "tool_call", "token", "citations", "done"]
    assert events[0][1] == {"id": "call_1", "name": "get_order_status", "arguments": '{"order_id": 10452}',
                            "ok": True, "error": None, "iteration": 1}
    assert events[2][1] == {"text": "Order 10452 has shipped and is in transit."}
    done = events[-1][1]
    assert done["answer"] == "Order 10452 has shipped and is in transit."
    assert (done["usage"]["tokens_in"], done["usage"]["tokens_out"]) == (24, 16)  # two model calls
    assert fake_order_tools == ["get_order_status", "track_shipment"]

    assistant = db.scalars(select(Message).where(Message.id == done["message_id"])).one()
    assert [(c["name"], c["ok"], c["iteration"]) for c in assistant.tool_calls] == [
        ("get_order_status", True, 1), ("track_shipment", True, 1)]
    stored = client.get(f"/api/conversations/{conversation_id}/messages", headers=as_user(editor)).json()
    assert stored[-1]["tool_calls"][1]["name"] == "track_shipment"
    assert "no document in the selected knowledge base" in fake_llm.calls[0][-1]["content"]


def test_employee_is_offered_stock_only_and_refused_order_data(
    client, fake_llm, make_user, kb_general, db, no_documents, fake_order_tools
) -> None:
    employee = make_user(role="employee")
    fake_llm.tool_rounds = [[ORDER_CALL]]  # the model asks anyway (a bug or an injection)
    fake_llm.reply = "I cannot access order data with your role."

    _, events = ask(client, employee, kb_general, "When does order 10452 arrive?")

    offered = [t["function"]["name"] for t in fake_llm.tools[0]]
    assert offered == ["get_stock_level"]
    assert events[0] == ("tool_call", {"id": "call_1", "name": "get_order_status", "arguments": '{"order_id": 10452}',
                                       "ok": False, "error": "permission_denied", "iteration": 1})
    assert events[-1][1]["answer"] == "I cannot access order data with your role."
    assert fake_order_tools == []

"""P4: the tool permission re-check at execution time (Lab 10, step 9).

registry.execute() is the one function every tool call passes through. It must use the role stored in the database
now, not the role the user had when the chat started, and log every denial as `tool_denied`.
The order handler is replaced, so no inventory database is needed; a denied call must never reach it.
"""

import logging
from dataclasses import replace

import pytest
from sqlalchemy import text

from app.services.tools import registry

pytestmark = pytest.mark.db

ORDER_ARGS = '{"order_id": 10452}'


@pytest.fixture
def order_handler(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Replace get_order_status's handler; returns the order ids it was called with."""
    calls: list[int] = []

    def handler(args, user):
        calls.append(args.order_id)
        return {"order_id": args.order_id, "status": "shipped"}

    tool = replace(registry.TOOLS["get_order_status"], handler=handler)
    monkeypatch.setitem(registry.TOOLS, "get_order_status", tool)
    return calls


def denials(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.getMessage() == "tool_denied"]


def test_employee_denied_get_order_status(db, make_user, order_handler, caplog) -> None:
    employee = make_user(role="employee")

    with caplog.at_level(logging.INFO):
        outcome = registry.execute("get_order_status", ORDER_ARGS, employee)

    assert outcome["ok"] is False and outcome["error"] == "permission_denied"
    assert order_handler == []
    assert len(denials(caplog)) == 1


def test_role_change_mid_conversation_denied(db, make_user, order_handler) -> None:
    editor = make_user(role="editor", department="Operations")
    assert registry.execute("get_order_status", ORDER_ARGS, editor)["ok"] is True  # allowed at the start

    # An admin demotes the editor while the chat goes on. The User object in memory still says "editor".
    db.execute(text("UPDATE users SET role = 'employee' WHERE id = :id"), {"id": editor.id})
    outcome = registry.execute("get_order_status", ORDER_ARGS, editor)

    assert outcome["ok"] is False and outcome["error"] == "permission_denied"
    assert order_handler == [10452]  # only the first call ran


def test_denial_logged(db, make_user, order_handler, caplog) -> None:
    employee = make_user(role="employee")

    with caplog.at_level(logging.INFO):
        registry.execute("get_order_status", '{"order_id": "not a number"}', employee)

    [record] = denials(caplog)
    assert record.levelno == logging.WARNING
    assert record.__dict__["tool"] == "get_order_status"
    assert record.__dict__["user_id"] == str(employee.id)
    [call_line] = [r for r in caplog.records if r.getMessage() == "tool_call"]
    assert (call_line.__dict__["ok"], call_line.__dict__["error"]) == (False, "permission_denied")

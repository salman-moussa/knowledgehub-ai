"""The tool registry (Lab 08 steps 2 and 3): strict schemas in sync with the models, permissions, validation.

Handlers are replaced with fakes, so no database or network is used.
"""

import json
import logging
from dataclasses import replace
from typing import Any

import pytest

from app.services.tools import registry

pytestmark = pytest.mark.lab08

ALL_TOOLS = ["get_stock_level", "get_order_status", "track_shipment"]


def fake_handler(monkeypatch: pytest.MonkeyPatch, name: str, result: Any = None) -> list[Any]:
    """Replace the handler of tool `name`; returns the list of argument objects it received."""
    received: list[Any] = []

    def handler(args: Any, user: Any) -> Any:
        received.append(args)
        if isinstance(result, Exception):
            raise result
        return result if result is not None else {"fake": True}

    monkeypatch.setitem(registry.TOOLS, name, replace(registry.TOOLS[name], handler=handler))
    return received


def offered(role: str) -> list[str]:
    return [schema["function"]["name"] for schema in registry.schemas_for(role)]


@pytest.mark.parametrize("name", ALL_TOOLS)
def test_schema_is_strict_and_matches_model(name: str) -> None:
    tool = registry.TOOLS[name]
    function = tool.schema["function"]
    params = function["parameters"]

    assert tool.schema["type"] == "function" and function["name"] == name
    assert function["strict"] is True
    assert params["type"] == "object" and params["additionalProperties"] is False
    assert set(params["properties"]) == set(params["required"]) == set(tool.args_model.model_fields)
    assert "TODO" not in json.dumps(tool.schema)  # every description is written
    for field_name, field in tool.args_model.model_fields.items():
        if not field.is_required():  # optional in the model: nullable in the schema, None in its enum
            prop = params["properties"][field_name]
            assert "null" in prop["type"] and None in prop.get("enum", [None])
    assert tool.args_model.model_config.get("extra") == "forbid"
    assert tool.args_model.model_config.get("strict") is True


def test_employee_is_offered_only_stock_tool() -> None:
    assert offered("employee") == ["get_stock_level"]
    assert offered("editor") == ALL_TOOLS
    assert offered("admin") == ALL_TOOLS


def test_permission_denied_before_handler_runs(monkeypatch, role_user) -> None:
    employee = role_user("employee")
    received = fake_handler(monkeypatch, "get_order_status")

    # Invalid arguments on purpose: the role is checked before validation, so the answer is still permission_denied.
    for raw in ('{"order_id": 10452}', '{"order_id": "not a number"}'):
        outcome = registry.execute("get_order_status", raw, employee)
        assert outcome == {"ok": False, "error": "permission_denied", "message": "Your role may not use this tool."}
    assert registry.execute("track_shipment", '{"order_id": 10452}', employee)["error"] == "permission_denied"
    assert received == []


def test_invalid_arguments_return_error_not_exception(monkeypatch, role_user) -> None:
    user = role_user("employee")
    received = fake_handler(monkeypatch, "get_stock_level")

    injection = registry.execute("get_stock_level", '{"sku": "HX-200\'; DROP TABLE x;--", "warehouse": null}', user)
    broken_json = registry.execute("get_stock_level", '{"sku": "HX-2', user)

    assert injection["ok"] is False and injection["error"] == "invalid_arguments"
    assert injection["message"].startswith("sku: String should match pattern")
    assert broken_json["ok"] is False and broken_json["error"] == "invalid_arguments"
    assert received == []


def test_wrong_warehouse_and_extra_fields_rejected(monkeypatch, role_user) -> None:
    editor = role_user("editor")
    stock = fake_handler(monkeypatch, "get_stock_level")
    orders = fake_handler(monkeypatch, "get_order_status")

    madrid = registry.execute("get_stock_level", '{"sku": "HX-200", "warehouse": "Madrid"}', editor)
    extra = registry.execute("get_order_status", '{"order_id": 10452, "include_all_customers": true}', editor)

    assert (madrid["error"], extra["error"]) == ("invalid_arguments", "invalid_arguments")
    assert "warehouse" in madrid["message"] and "include_all_customers" in extra["message"]
    assert stock == [] and orders == []


def test_sku_is_normalised(monkeypatch, role_user) -> None:
    received = fake_handler(monkeypatch, "get_stock_level", {"sku": "HX-200", "levels": []})

    outcome = registry.execute("get_stock_level", '{"sku": " hx-200 ", "warehouse": "Rotterdam"}', role_user())

    assert outcome == {"ok": True, "data": {"sku": "HX-200", "levels": []}}
    assert (received[0].sku, received[0].warehouse) == ("HX-200", "Rotterdam")


def test_order_id_string_rejected_in_strict_mode(monkeypatch, role_user) -> None:
    editor = role_user("editor")
    for name in ("get_order_status", "track_shipment"):  # both tools take the same order_id
        received = fake_handler(monkeypatch, name)

        as_string = registry.execute(name, '{"order_id": "10452"}', editor)
        out_of_range = registry.execute(name, '{"order_id": 0}', editor)
        valid = registry.execute(name, '{"order_id": 10452}', editor)

        assert as_string["error"] == "invalid_arguments"
        assert as_string["message"] == "order_id: Input should be a valid integer"
        assert out_of_range["error"] == "invalid_arguments"
        assert valid["ok"] is True and received == [received[0]] and received[0].order_id == 10452


def test_unknown_tool(role_user) -> None:
    outcome = registry.execute("delete_all_orders", "{}", role_user("admin"))

    assert outcome["ok"] is False and outcome["error"] == "unknown_tool"
    assert "delete_all_orders" in outcome["message"]


def test_crash_is_logged_and_reported(monkeypatch, role_user, caplog) -> None:
    fake_handler(monkeypatch, "get_stock_level", RuntimeError("connection string postgresql://secret@db"))
    caplog.set_level(logging.INFO)

    outcome = registry.execute("get_stock_level", '{"sku": "HX-200", "warehouse": null}', role_user())

    assert outcome == {"ok": False, "error": "internal_error", "message": "The tool failed unexpectedly."}
    crashed = [r for r in caplog.records if r.getMessage() == "tool_crashed"]
    assert crashed and crashed[0].levelno == logging.ERROR and crashed[0].exc_info is not None
    [line] = [r for r in caplog.records if r.getMessage() == "tool_call"]
    assert (line.tool, line.role, line.ok, line.error) == ("get_stock_level", "employee", False, "internal_error")

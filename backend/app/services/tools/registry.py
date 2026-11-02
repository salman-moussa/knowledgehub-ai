"""The tool registry (Session 8): which tools exist, who may call them, and the one place where a call is checked.

execute() is the only way a tool runs. _execute() checks, in this order: the tool exists, the user's role may use
it, the arguments are valid, then runs the handler and returns a typed result:
    {"ok": True, "data": {...}}  or  {"ok": False, "error": "<code>", "message": "<safe text>"}
Every call writes one `tool_call` log line (tool, arguments, user, role, ok, error, latency), never the result data.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from app.models import User
from app.services.tools import inventory, shipping
from app.services.tools.errors import ToolError

logger = logging.getLogger(__name__)

ARGUMENTS_LOG_CHARS = 200


@dataclass(frozen=True)
class Tool:
    name: str
    schema: dict[str, Any]  # the strict JSON schema offered to the model
    args_model: type[BaseModel]  # the server-side gate for the arguments
    handler: Callable[[Any, User], dict[str, Any]]  # handler(validated_args, user) -> data; raises ToolError
    allowed_roles: frozenset[str]


ALL_ROLES = frozenset({"employee", "editor", "admin"})
ORDER_ROLES = frozenset({"editor", "admin"})

TOOLS: dict[str, Tool] = {
    tool.name: tool
    for tool in (
        Tool("get_stock_level", inventory.STOCK_SCHEMA, inventory.StockArgs, inventory.get_stock_level, ALL_ROLES),
        Tool("get_order_status", inventory.ORDER_SCHEMA, inventory.OrderArgs, inventory.get_order_status, ORDER_ROLES),
        # A shipment reveals the order, so tracking has the same roles as get_order_status.
        Tool("track_shipment", shipping.SHIPMENT_SCHEMA, shipping.ShipmentArgs, shipping.track_shipment, ORDER_ROLES),
    )
}


def schemas_for(role: str) -> list[dict[str, Any]]:
    """The schemas offered to the model for this role. _execute() checks the role again."""
    return [tool.schema for tool in TOOLS.values() if role in tool.allowed_roles]


def _execute(name: str, raw_arguments: str, user: User) -> dict[str, Any]:
    tool = TOOLS.get(name)
    # TODO(lab-08) 1: unknown tool -> {"ok": False, "error": "unknown_tool", "message": ...}
    # TODO(lab-08) 2: user.role not in tool.allowed_roles -> "permission_denied"
    #                 (the role comes from the authenticated user, never from the arguments)
    # TODO(lab-08) 3: args = tool.args_model.model_validate_json(raw_arguments);
    #                 on ValidationError -> "invalid_arguments" with a short message
    #                 built from exc.errors() ("loc: msg; loc: msg")
    # TODO(lab-08) 4: data = tool.handler(args, user)
    #                 ToolError -> {"ok": False, "error": exc.code, "message": exc.message}
    #                 any other Exception -> logger.exception("tool_crashed", ...) and
    #                 {"ok": False, "error": "internal_error", "message": "The tool failed unexpectedly."}
    # TODO(lab-08) 5: return {"ok": True, "data": data}
    raise NotImplementedError(f"TODO(lab-08): registry._execute() for {tool.name if tool else name}")


def execute(name: str, raw_arguments: str, user: User) -> dict[str, Any]:
    """Run one tool call for this user and log it. Never raises for a bad call: the result says what went wrong."""
    start = time.perf_counter()
    outcome = _execute(name, raw_arguments, user)
    logger.info(
        "tool_call",
        extra={
            "tool": name,
            "arguments": raw_arguments[:ARGUMENTS_LOG_CHARS],
            "user_id": str(user.id),
            "role": user.role,
            "ok": outcome["ok"],
            "error": outcome.get("error"),
            "latency_ms": int((time.perf_counter() - start) * 1000),
        },
    )
    return outcome

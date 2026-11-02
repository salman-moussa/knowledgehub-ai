"""Inventory tools (Session 8): live stock levels and order status from schema `inventory`, read-only.

Hand-written in Lab 08 step 2: StockArgs, OrderArgs, STOCK_SCHEMA, ORDER_SCHEMA (the contract with the model).
Written by the AI agent with prompt F1, then reviewed: STOCK_SQL, ORDER_SQL, _query(), get_stock_level(),
get_order_status(). Only app.db.readonly_engine may be used here (role kh_readonly).
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.db import readonly_engine
from app.models import User
from app.services.tools.errors import ToolError

Warehouse = Literal["Lisbon", "Rotterdam", "Casablanca"]


class StockArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sku: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{1,19}$")
    warehouse: Warehouse | None = None

    @field_validator("sku", mode="before")
    @classmethod
    def normalise_sku(cls, value: Any) -> Any:
        # TODO(lab-08): strip spaces and upper-case strings; return other types unchanged
        return value


class OrderArgs(BaseModel):
    # TODO(lab-08): forbid extra fields, strict mode, order_id: int between 1 and 99_999_999
    pass


STOCK_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "get_stock_level",
        "description": "TODO(lab-08): when to use it and what it returns",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "sku": {"type": "string", "description": "TODO(lab-08)"},
                # TODO(lab-08): "warehouse", nullable enum of the three cities
            },
            "required": [],  # TODO(lab-08)
            "additionalProperties": False,
        },
    },
}

ORDER_SCHEMA: dict[str, Any] = {}  # TODO(lab-08): name "get_order_status", one required integer "order_id"


def get_stock_level(args: StockArgs, user: User) -> dict[str, Any]:
    """Live stock of one SKU per warehouse: {"sku", "name", "levels": [...]}. Raises ToolError."""
    raise NotImplementedError("TODO(lab-08): prompt F1 (STOCK_SQL, _query(), get_stock_level)")


def get_order_status(args: OrderArgs, user: User) -> dict[str, Any]:
    """One order: {"order_id", "sku", "qty", "status", "created_at"}. Raises ToolError."""
    raise NotImplementedError("TODO(lab-08): prompt F1 (ORDER_SQL, get_order_status)")

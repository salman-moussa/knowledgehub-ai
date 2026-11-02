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
        return value.strip().upper() if isinstance(value, str) else value


class OrderArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    order_id: int = Field(ge=1, le=99_999_999)


STOCK_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "get_stock_level",
        "description": (
            "Get live stock for one Meridian product SKU. Use it for questions about "
            "quantities, availability or stock in a warehouse. Returns on-hand, reserved "
            "and available quantities per warehouse."
        ),
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "sku": {
                    "type": "string",
                    "description": "Product SKU exactly as the user wrote it, for example HX-200 or TL-55.",
                },
                "warehouse": {
                    "type": ["string", "null"],
                    "enum": ["Lisbon", "Rotterdam", "Casablanca", None],
                    "description": "Warehouse city, or null for all warehouses.",
                },
            },
            "required": ["sku", "warehouse"],
            "additionalProperties": False,
        },
    },
}

ORDER_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "get_order_status",
        "description": (
            "Get the live status of one Meridian customer order. Use it for questions about an order's "
            "status, product or quantity. Returns order id, SKU, quantity, status and creation date."
        ),
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "order_id": {
                    "type": "integer",
                    "description": "Meridian order number, for example 10452.",
                },
            },
            "required": ["order_id"],
            "additionalProperties": False,
        },
    },
}


def get_stock_level(args: StockArgs, user: User) -> dict[str, Any]:
    """Live stock of one SKU per warehouse: {"sku", "name", "levels": [...]}. Raises ToolError."""
    raise NotImplementedError("TODO(lab-08): prompt F1 (STOCK_SQL, _query(), get_stock_level)")


def get_order_status(args: OrderArgs, user: User) -> dict[str, Any]:
    """One order: {"order_id", "sku", "qty", "status", "created_at"}. Raises ToolError."""
    raise NotImplementedError("TODO(lab-08): prompt F1 (ORDER_SQL, get_order_status)")

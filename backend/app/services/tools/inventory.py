"""Inventory tools (Session 8): live stock levels and order status from schema `inventory`, read-only.

Hand-written in Lab 08 step 2: StockArgs, OrderArgs, STOCK_SCHEMA, ORDER_SCHEMA (the contract with the model).
Written by the AI agent with prompt F1, then reviewed: STOCK_SQL, ORDER_SQL, _query(), get_stock_level(),
get_order_status(). Only app.db.readonly_engine may be used here (role kh_readonly).
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import TextClause, text
from sqlalchemy.exc import OperationalError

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


# Fixed SQL: values travel only as bound parameters. Never select unit_price_eur or customer_name.
STOCK_SQL = text(
    """
    SELECT p.sku, p.name, w.city AS warehouse,
           s.qty_on_hand, s.qty_reserved,
           s.qty_on_hand - s.qty_reserved AS qty_available,
           s.updated_at
    FROM inventory.stock AS s
    JOIN inventory.products AS p ON p.sku = s.sku
    JOIN inventory.warehouses AS w ON w.id = s.warehouse_id
    WHERE s.sku = :sku
      AND (CAST(:warehouse AS text) IS NULL OR w.city = :warehouse)
    ORDER BY w.city
    """
)
ORDER_SQL = text("SELECT id, sku, qty, status, created_at FROM inventory.orders WHERE id = :order_id")


def _query(sql: TextClause, params: dict[str, Any]) -> list[dict[str, Any]]:
    try:
        with readonly_engine.connect() as conn:
            return [dict(row) for row in conn.execute(sql, params).mappings().all()]
    except OperationalError as exc:
        raise ToolError("data_unavailable", "The inventory database is not responding.") from exc


def get_stock_level(args: StockArgs, user: User) -> dict[str, Any]:
    """Live stock of one SKU per warehouse: {"sku", "name", "levels": [...]}. Raises ToolError."""
    rows = _query(STOCK_SQL, {"sku": args.sku, "warehouse": args.warehouse})
    if not rows:
        raise ToolError("not_found", f"No stock records for SKU {args.sku}.")
    return {
        "sku": rows[0]["sku"],
        "name": rows[0]["name"],
        "levels": [
            {
                "warehouse": r["warehouse"],
                "qty_on_hand": r["qty_on_hand"],
                "qty_reserved": r["qty_reserved"],
                "qty_available": r["qty_available"],
                "updated_at": r["updated_at"].isoformat(),
            }
            for r in rows
        ],
    }


def get_order_status(args: OrderArgs, user: User) -> dict[str, Any]:
    """One order: {"order_id", "sku", "qty", "status", "created_at"}. Raises ToolError."""
    rows = _query(ORDER_SQL, {"order_id": args.order_id})
    if not rows:
        raise ToolError("not_found", f"No order with id {args.order_id}.")
    order = rows[0]
    return {
        "order_id": order["id"],
        "sku": order["sku"],
        "qty": order["qty"],
        "status": order["status"],
        "created_at": order["created_at"].isoformat(),
    }

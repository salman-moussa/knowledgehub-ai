"""Instructor fix of ai_tools.py (Debugging Challenge #2). Published after the Lab 08 deadline.

Fix 1: fixed SQL with bound parameters. Fix 2: an explicit httpx timeout. Fix 3: Pydantic argument models
(extra="forbid", strict=True). Fix 4: typed ToolError instead of swallowed errors.
Bonus: the API key lives in the client headers and is never logged; the client is closed after use.
"""

import logging
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.config import settings
from app.db import readonly_engine
from app.services.tools.errors import ToolError

logger = logging.getLogger(__name__)


class StockArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sku: str = Field(pattern=r"^[A-Z0-9][A-Z0-9-]{1,19}$")
    warehouse: Literal["Lisbon", "Rotterdam", "Casablanca"] | None = None


class OrderArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    order_id: int = Field(ge=1, le=99_999_999)


def _validate(model: type[BaseModel], args: dict) -> Any:
    try:
        return model.model_validate(args)
    except ValidationError as exc:  # fix 3: validate before touching the database or network
        raise ToolError("invalid_arguments", str(exc.errors(include_url=False))) from exc


def make_client() -> httpx.Client:
    # fix 2: explicit timeout; bonus: key in client headers, never in logs
    return httpx.Client(
        base_url=settings.shipping_api_url,
        headers={"X-Api-Key": settings.shipping_api_key},
        timeout=httpx.Timeout(3.0, connect=2.0),
    )


def _rows(sql: str, params: dict) -> list[dict]:
    try:
        with readonly_engine.connect() as conn:
            return [dict(r) for r in conn.execute(text(sql), params).mappings().all()]
    except OperationalError as exc:  # fix 4: typed error instead of None
        logger.exception("inventory_query_failed")
        raise ToolError("data_unavailable", "The inventory database is not responding.") from exc


def get_stock_level(args: dict) -> dict:
    a = _validate(StockArgs, args)
    rows = _rows(  # fix 1: fixed SQL, values sent as bound parameters
        """
        SELECT w.city AS warehouse, s.qty_on_hand, s.qty_reserved
        FROM inventory.stock s
        JOIN inventory.warehouses w ON w.id = s.warehouse_id
        WHERE s.sku = :sku
          AND (CAST(:warehouse AS text) IS NULL OR w.city = :warehouse)
        """,
        {"sku": a.sku, "warehouse": a.warehouse},
    )
    if not rows:
        raise ToolError("not_found", f"No stock records for SKU {a.sku}.")
    return {"sku": a.sku, "levels": rows}


def get_order_status(args: dict) -> dict:
    a = _validate(OrderArgs, args)
    rows = _rows("SELECT id, sku, qty, status FROM inventory.orders WHERE id = :order_id", {"order_id": a.order_id})
    if not rows:
        raise ToolError("not_found", f"No order with id {a.order_id}.")
    return rows[0]


def track_shipment(args: dict) -> dict:
    a = _validate(OrderArgs, args)
    logger.info("shipping_api_call", extra={"order_id": a.order_id})
    try:
        with make_client() as client:
            response = client.get("/shipments", params={"order_id": a.order_id})
    except httpx.TransportError as exc:
        logger.warning("shipping_api_unreachable", extra={"error": type(exc).__name__})
        raise ToolError("upstream_unavailable", "The shipping service did not respond.") from exc
    if response.status_code != 200:
        raise ToolError("upstream_error", f"The shipping service returned HTTP {response.status_code}.")
    return response.json()

"""AI-generated draft of the Meridian inventory and shipping tools.

Debugging Challenge #2. This file was produced by an AI coding agent from a short prompt.
It runs, and it returns plausible answers in a happy-path demo. Find the bugs.
"""

import logging

import httpx
from sqlalchemy import text

from app.config import settings
from app.db import readonly_engine

logger = logging.getLogger(__name__)


def make_client() -> httpx.Client:
    # Disable the timeout so chaos-mode latency does not cause spurious failures.
    return httpx.Client(base_url=settings.shipping_api_url, timeout=None)


def get_stock_level(args: dict) -> dict | None:
    sku = args.get("sku")
    warehouse = args.get("warehouse")
    sql = f"""
        SELECT w.city AS warehouse, s.qty_on_hand, s.qty_reserved
        FROM inventory.stock s
        JOIN inventory.warehouses w ON w.id = s.warehouse_id
        WHERE s.sku = '{sku}'
    """
    if warehouse:
        sql += f" AND w.city = '{warehouse}'"
    try:
        with readonly_engine.connect() as conn:
            rows = conn.execute(text(sql)).mappings().all()
        return {"sku": sku, "levels": [dict(r) for r in rows]}
    except Exception:
        return None


def get_order_status(args: dict) -> dict | None:
    order_id = args["order_id"]
    try:
        with readonly_engine.connect() as conn:
            row = conn.execute(
                text(f"SELECT id, sku, qty, status FROM inventory.orders WHERE id = {order_id}")
            ).mappings().first()
        return dict(row) if row else {}
    except Exception:
        pass


def track_shipment(args: dict) -> dict | None:
    headers = {"X-Api-Key": settings.shipping_api_key}
    logger.info("calling shipping api", extra={"headers": headers, "tool_args": args})
    try:
        client = make_client()
        response = client.get("/shipments", params={"order_id": args.get("order_id")}, headers=headers)
        return response.json()
    except Exception as e:
        logger.debug(e)
        return None

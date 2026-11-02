"""Shipment tracking tool (Session 8): the Meridian Shipping API, with timeouts and bounded retries.

Hand-written in Lab 08 step 2: ShipmentArgs, SHIPMENT_SCHEMA.
Written by the AI agent with prompt F2, then reviewed: make_client(), _get() with retries, track_shipment().
The base URL and the key come from settings only; the model controls nothing but order_id.
"""

import logging
import random
import time
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.config import settings
from app.models import User
from app.services.tools.errors import ToolError

logger = logging.getLogger(__name__)

TIMEOUT = httpx.Timeout(3.0, connect=2.0)  # seconds; never None
RETRY_STATUSES = {500, 502, 503, 504}
MAX_ATTEMPTS = 3
BACKOFF_SECONDS = 0.2
SHIPMENT_FIELDS = ("tracking_id", "carrier", "status", "eta", "last_event")
_sleep = time.sleep  # replaced in tests


class ShipmentArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    order_id: int = Field(ge=1, le=99_999_999)


SHIPMENT_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "track_shipment",
        "description": (
            "Track the delivery of one Meridian customer order with the carrier. Use it for questions about "
            "where an order is, when it arrives or its delivery date. Returns tracking id, carrier, status, "
            "estimated delivery date and the last tracking event."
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


def make_client() -> httpx.Client:
    """The only way to reach the shipping API: fixed base URL and key from settings, explicit timeouts."""
    return httpx.Client(
        base_url=settings.shipping_api_url,
        headers={"X-Api-Key": settings.shipping_api_key},
        timeout=TIMEOUT,
    )


def _get(client: httpx.Client, path: str, params: dict[str, Any]) -> httpx.Response:
    """GET with retries on timeouts, connection errors and 5xx. Safe because GET is idempotent."""
    last_error = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = client.get(path, params=params)
        except httpx.TransportError as exc:  # includes every timeout type
            last_error = type(exc).__name__
        else:
            if response.status_code not in RETRY_STATUSES:
                return response
            last_error = f"HTTP {response.status_code}"
        logger.warning("shipping_api_retry", extra={"attempt": attempt, "error": last_error})
        if attempt < MAX_ATTEMPTS:
            _sleep(BACKOFF_SECONDS * 2 ** (attempt - 1) + random.uniform(0, 0.1))
    raise ToolError(
        "upstream_unavailable",
        f"The shipping service did not respond after {MAX_ATTEMPTS} attempts ({last_error}).",
    )


def track_shipment(args: ShipmentArgs, user: User) -> dict[str, Any]:
    """{"order_id", "shipments": [{"tracking_id", "carrier", "status", "eta", "last_event"}]}. Raises ToolError."""
    params: dict[str, Any] = {"order_id": args.order_id}
    if settings.shipping_chaos:
        params["chaos"] = 1
    with make_client() as client:
        response = _get(client, "/shipments", params)
    if response.status_code in (401, 403):
        logger.error("shipping_api_auth_failed", extra={"status": response.status_code})
        raise ToolError("upstream_auth", "The shipping service rejected our credentials.")
    if response.status_code != 200:
        raise ToolError("upstream_error", f"The shipping service returned HTTP {response.status_code}.")
    shipments = response.json().get("shipments", [])
    if not shipments:
        raise ToolError("not_found", f"No shipment found for order {args.order_id}.")
    return {"order_id": args.order_id, "shipments": [{k: s.get(k) for k in SHIPMENT_FIELDS} for s in shipments]}

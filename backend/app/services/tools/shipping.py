"""Shipment tracking tool (Session 8): the Meridian Shipping API, with timeouts and bounded retries.

Hand-written in Lab 08 step 2: ShipmentArgs, SHIPMENT_SCHEMA.
Written by the AI agent with prompt F2, then reviewed: make_client(), _get() with retries, track_shipment().
The base URL and the key come from settings only; the model controls nothing but order_id.
"""

import logging
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.config import settings
from app.models import User
from app.services.tools.errors import ToolError

logger = logging.getLogger(__name__)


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


def track_shipment(args: ShipmentArgs, user: User) -> dict[str, Any]:
    """{"order_id", "shipments": [{"tracking_id", "carrier", "status", "eta", "last_event"}]}. Raises ToolError."""
    raise NotImplementedError("TODO(lab-08): prompt F2 (make_client, _get with retries, track_shipment)")

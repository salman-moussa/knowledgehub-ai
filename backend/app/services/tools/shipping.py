"""Shipment tracking tool (Session 8): the Meridian Shipping API, with timeouts and bounded retries.

Hand-written in Lab 08 step 2: ShipmentArgs, SHIPMENT_SCHEMA.
Written by the AI agent with prompt F2, then reviewed: make_client(), _get() with retries, track_shipment().
The base URL and the key come from settings only; the model controls nothing but order_id.
"""

import logging
from typing import Any

from pydantic import BaseModel

from app.config import settings
from app.models import User
from app.services.tools.errors import ToolError

logger = logging.getLogger(__name__)


class ShipmentArgs(BaseModel):
    # TODO(lab-08): the same rules as OrderArgs
    pass


SHIPMENT_SCHEMA: dict[str, Any] = {}  # TODO(lab-08): name "track_shipment", one required integer "order_id"


def track_shipment(args: ShipmentArgs, user: User) -> dict[str, Any]:
    """{"order_id", "shipments": [{"tracking_id", "carrier", "status", "eta", "last_event"}]}. Raises ToolError."""
    raise NotImplementedError("TODO(lab-08): prompt F2 (make_client, _get with retries, track_shipment)")

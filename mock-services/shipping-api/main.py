"""Meridian Shipping API: a small mock of an external carrier service (Session 8). Synthetic data only.

    GET /shipments?order_id=10452   -> {"shipments": [...]}  (an empty list when the order has no shipment)
    GET /shipments/MSH-7Q2K9        -> one shipment, or 404
    GET /health                     -> {"status": "ok"}  (no key needed)

Every /shipments call needs the header X-Api-Key (env SHIPPING_API_KEY, default test-shipping-key), else 401.
Add ?chaos=1 to make a call unreliable on purpose: about 1 call in 4 answers HTTP 500 and about 1 in 4 waits
3.5 to 5 seconds before answering (longer than the backend's 3-second read timeout).

Run with Docker:  docker compose up -d shipping-api            (port 8090)
Run without:      cd backend && uv run uvicorn --app-dir ../mock-services/shipping-api main:app --port 8090
"""

import json
import os
import random
import secrets
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException

API_KEY = os.environ.get("SHIPPING_API_KEY", "test-shipping-key")
# In the container the file is mounted at /data/shipments.json (Dockerfile); locally it is read from data/seed/.
SHIPMENTS_FILE = Path(
    os.environ.get("SHIPMENTS_FILE") or Path(__file__).resolve().parents[2] / "data" / "seed" / "shipments.json"
)

CHAOS_ERROR_RATE = 0.25
CHAOS_SLOW_RATE = 0.25
CHAOS_DELAY_SECONDS = (3.5, 5.0)

SHIPMENTS: list[dict[str, Any]] = json.loads(SHIPMENTS_FILE.read_text(encoding="utf-8"))["shipments"]

app = FastAPI(title="Meridian Shipping API (mock)", version="1.0.0")


def _check_key(x_api_key: str | None) -> None:
    if x_api_key is None or not secrets.compare_digest(x_api_key, API_KEY):
        raise HTTPException(status_code=401, detail="invalid or missing API key")


def _chaos(enabled: int) -> None:
    """With chaos on, fail or slow down some calls at random."""
    if not enabled:
        return
    roll = random.random()
    if roll < CHAOS_ERROR_RATE:
        raise HTTPException(status_code=500, detail="chaos: internal error")
    if roll < CHAOS_ERROR_RATE + CHAOS_SLOW_RATE:
        time.sleep(random.uniform(*CHAOS_DELAY_SECONDS))


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/shipments")
def shipments_for_order(
    order_id: int, chaos: int = 0, x_api_key: str | None = Header(default=None)
) -> dict[str, list[dict[str, Any]]]:
    _check_key(x_api_key)
    _chaos(chaos)
    return {"shipments": [s for s in SHIPMENTS if s["order_id"] == order_id]}


@app.get("/shipments/{tracking_id}")
def shipment(tracking_id: str, chaos: int = 0, x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
    _check_key(x_api_key)
    _chaos(chaos)
    for item in SHIPMENTS:
        if item["tracking_id"] == tracking_id:
            return item
    raise HTTPException(status_code=404, detail="shipment not found")

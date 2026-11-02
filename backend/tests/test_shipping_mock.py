"""The mock Meridian Shipping API (mock-services/shipping-api), run in-process with TestClient: no network."""

import importlib.util
import sys

import pytest
from fastapi.testclient import TestClient

from app.config import REPO_ROOT

MOCK = REPO_ROOT / "mock-services" / "shipping-api" / "main.py"
_spec = importlib.util.spec_from_file_location("shipping_mock", MOCK)
assert _spec is not None and _spec.loader is not None
mock = importlib.util.module_from_spec(_spec)
sys.modules["shipping_mock"] = mock
_spec.loader.exec_module(mock)

KEY = {"X-Api-Key": "test-shipping-key"}


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(mock, "API_KEY", "test-shipping-key")
    return TestClient(mock.app)


def test_key_is_required(api: TestClient) -> None:
    assert api.get("/shipments", params={"order_id": 10452}).status_code == 401
    assert api.get("/shipments", params={"order_id": 10452}, headers={"X-Api-Key": "wrong"}).status_code == 401
    assert api.get("/health").json() == {"status": "ok"}


def test_order_10452_is_in_transit(api: TestClient) -> None:
    response = api.get("/shipments", params={"order_id": 10452}, headers=KEY)

    assert response.status_code == 200
    [shipment] = response.json()["shipments"]
    assert (shipment["tracking_id"], shipment["carrier"], shipment["status"], shipment["eta"]) == (
        "MSH-7Q2K9", "Meridian Freight", "in_transit", "2026-10-22"
    )
    assert api.get("/shipments/MSH-7Q2K9", headers=KEY).json() == shipment
    assert api.get("/shipments/MSH-NOPE", headers=KEY).status_code == 404
    assert api.get("/shipments", params={"order_id": 99}, headers=KEY).json() == {"shipments": []}


def test_chaos_mode_can_fail(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mock.random, "random", lambda: 0.1)  # below CHAOS_ERROR_RATE

    assert api.get("/shipments", params={"order_id": 10452, "chaos": 1}, headers=KEY).status_code == 500
    assert api.get("/shipments", params={"order_id": 10452}, headers=KEY).status_code == 200  # chaos is opt-in

"""Shipping client (Lab 08 step 5, prompt F2): httpx.MockTransport instead of the network, and no real sleeping."""

import logging
from collections.abc import Callable

import httpx
import pytest

from app.services.tools import shipping
from app.services.tools.errors import ToolError
from app.services.tools.shipping import ShipmentArgs

pytestmark = pytest.mark.lab08

ORDER = ShipmentArgs(order_id=10452)
SHIPMENT = {
    "tracking_id": "MSH-7Q2K9", "order_id": 10452, "carrier": "Meridian Freight", "status": "in_transit",
    "eta": "2026-10-22", "last_event": {"time": "2026-10-19T08:40:00Z", "description": "Departed Rotterdam hub"},
}

Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture(autouse=True)
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """No real waiting between retries; the test can check the backoff."""
    waited: list[float] = []
    monkeypatch.setattr(shipping, "_sleep", waited.append)
    return waited


def serve(monkeypatch: pytest.MonkeyPatch, *answers: httpx.Response | Exception) -> list[httpx.Request]:
    """make_client() keeps its settings but sends requests to a MockTransport that gives `answers` in order."""
    requests: list[httpx.Request] = []
    real = shipping.make_client

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        answer = answers[min(len(requests), len(answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer

    def make() -> httpx.Client:
        with real() as configured:
            return httpx.Client(base_url=configured.base_url, headers=configured.headers,
                                timeout=configured.timeout, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(shipping, "make_client", make)
    return requests


def test_retry_on_500_then_success(monkeypatch, sleeps, caplog) -> None:
    requests = serve(monkeypatch, httpx.Response(500), httpx.Response(503),
                     httpx.Response(200, json={"shipments": [SHIPMENT]}))
    caplog.set_level(logging.WARNING)

    result = shipping.track_shipment(ORDER, user=None)

    assert len(requests) == 3
    assert result["shipments"][0]["tracking_id"] == "MSH-7Q2K9"
    retries = [(r.attempt, r.error) for r in caplog.records if r.getMessage() == "shipping_api_retry"]
    assert retries == [(1, "HTTP 500"), (2, "HTTP 503")]
    assert len(sleeps) == 2 and 0.2 <= sleeps[0] <= 0.3 and 0.4 <= sleeps[1] <= 0.5


def test_timeout_retried_then_gives_up(monkeypatch, sleeps) -> None:
    requests = serve(monkeypatch, httpx.ReadTimeout("timed out"))

    with pytest.raises(ToolError) as err:
        shipping.track_shipment(ORDER, user=None)

    assert len(requests) == shipping.MAX_ATTEMPTS == 3
    assert err.value.code == "upstream_unavailable"
    assert err.value.message == "The shipping service did not respond after 3 attempts (ReadTimeout)."
    assert len(sleeps) == 2  # no sleep after the last attempt


def test_401_is_not_retried(monkeypatch, caplog) -> None:
    requests = serve(monkeypatch, httpx.Response(401, json={"detail": "invalid or missing API key"}))
    caplog.set_level(logging.DEBUG)

    with pytest.raises(ToolError) as err:
        shipping.track_shipment(ORDER, user=None)

    assert len(requests) == 1
    assert err.value.code == "upstream_auth"
    [failure] = [r for r in caplog.records if r.getMessage() == "shipping_api_auth_failed"]
    assert failure.levelno == logging.ERROR
    assert all(shipping.settings.shipping_api_key not in str(r.__dict__) for r in caplog.records)


def test_chaos_flag_adds_query_param(monkeypatch) -> None:
    requests = serve(monkeypatch, httpx.Response(200, json={"shipments": [SHIPMENT]}))

    shipping.track_shipment(ORDER, user=None)
    monkeypatch.setattr(shipping.settings, "shipping_chaos", True)
    shipping.track_shipment(ORDER, user=None)

    assert dict(requests[0].url.params) == {"order_id": "10452"}
    assert dict(requests[1].url.params) == {"order_id": "10452", "chaos": "1"}
    assert requests[1].url.path == "/shipments"


def test_client_has_timeout() -> None:
    with shipping.make_client() as client:
        assert (client.timeout.connect, client.timeout.read) == (2.0, 3.0)
        assert client.headers["X-Api-Key"] == shipping.settings.shipping_api_key
        assert str(client.base_url).rstrip("/") == shipping.settings.shipping_api_url.rstrip("/")


def test_extra_fields_are_dropped(monkeypatch) -> None:
    noisy = {**SHIPMENT, "customer_name": "Halvenbrook Steelworks BV", "internal_note": "fragile"}
    serve(monkeypatch, httpx.Response(200, json={"shipments": [noisy], "page": 1}))

    result = shipping.track_shipment(ORDER, user=None)

    assert result == {"order_id": 10452, "shipments": [{k: SHIPMENT[k] for k in shipping.SHIPMENT_FIELDS}]}


def test_order_without_shipment_is_not_found(monkeypatch) -> None:
    serve(monkeypatch, httpx.Response(200, json={"shipments": []}))

    with pytest.raises(ToolError) as err:
        shipping.track_shipment(ShipmentArgs(order_id=10500), user=None)

    assert err.value.code == "not_found"

"""Readiness (Lab 11): GET /api/health/ready checks the database and the gateway and never shows error details."""

import logging
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from app.api import health
from app.api.health import get_readiness_checks
from app.main import app

FAKE_SECRET = "sk-team07-not-a-real-key"  # stands in for a value an error message could echo
ReadyWith = Callable[[bool, bool], Response]


@pytest.fixture
def ready_with(monkeypatch: pytest.MonkeyPatch) -> Iterator[ReadyWith]:
    """ready_with(db_ok, gateway_ok) -> the response of /api/health/ready with those check results."""
    monkeypatch.delenv("APP_VERSION", raising=False)

    def _get(db_ok: bool, gateway_ok: bool) -> Response:
        app.dependency_overrides[get_readiness_checks] = lambda: {"db": lambda: db_ok, "gateway": lambda: gateway_ok}
        return TestClient(app).get("/api/health/ready")

    yield _get
    app.dependency_overrides.pop(get_readiness_checks, None)


def test_ready_ok(ready_with: ReadyWith) -> None:
    response = ready_with(True, True)
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "version": "dev", "checks": {"db": "ok", "gateway": "ok"}}


def test_ready_db_down_returns_503(ready_with: ReadyWith) -> None:
    response = ready_with(False, True)
    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
    assert response.json()["checks"] == {"db": "fail", "gateway": "ok"}


def test_ready_gateway_down_returns_503(ready_with: ReadyWith) -> None:
    response = ready_with(True, False)
    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
    assert response.json()["checks"] == {"db": "ok", "gateway": "fail"}


def test_ready_hides_error_details(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    """The real checks fail with messages that hold a secret: neither the response nor the log may show it."""

    class BrokenEngine:
        def connect(self) -> None:
            raise RuntimeError(f"connection to postgresql://kh:{FAKE_SECRET}@db:5432/knowledgehub refused")

    class BrokenModels:
        def list(self) -> None:
            raise RuntimeError(f"Incorrect API key provided: {FAKE_SECRET}")

    class BrokenOpenAI:
        def __init__(self, **kwargs: object) -> None:
            self.models = BrokenModels()

    monkeypatch.setattr(health, "engine", BrokenEngine())
    monkeypatch.setattr(health, "OpenAI", BrokenOpenAI)
    with caplog.at_level(logging.WARNING):
        response = TestClient(app).get("/api/health/ready")

    assert response.status_code == 503
    assert response.json()["checks"] == {"db": "fail", "gateway": "fail"}
    assert FAKE_SECRET not in response.text and "refused" not in response.text
    assert FAKE_SECRET not in caplog.text
    assert "RuntimeError" in caplog.text  # the exception type is logged, its message is not


def test_ready_reports_version(monkeypatch: pytest.MonkeyPatch) -> None:
    """Student test (Lab 11, section 8): fails if the endpoint ignores APP_VERSION."""
    monkeypatch.setenv("APP_VERSION", "abc1234")
    app.dependency_overrides[get_readiness_checks] = lambda: {
        "db": lambda: True,
        "gateway": lambda: True,
    }
    try:
        response = TestClient(app).get("/api/health/ready")
        assert response.status_code == 200
        assert response.json()["version"] == "abc1234"
    finally:
        app.dependency_overrides.clear()

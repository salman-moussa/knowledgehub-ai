"""Debugging Challenge #2 (Lab 08 section 15). Run from backend/:  uv run pytest challenges/s08 -q

The helpers below are provided: FakeEngine records every SQL statement instead of running it, and mock_client()
answers the shipping calls with httpx.MockTransport. Do not edit them to make a test pass.
For each bug: add a test that FAILS on the seeded ai_tools.py, fix the module, and show the test passing.
Assert behaviour ("the SQL text does not contain the SKU", "raises ToolError with code invalid_arguments").
"""

from contextlib import contextmanager

import httpx
import pytest

from challenges.s08 import ai_tools


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None


class FakeEngine:
    """Records every statement instead of running it."""

    def __init__(self, rows=None, error=None):
        self.rows = rows if rows is not None else [{"warehouse": "Rotterdam", "qty_on_hand": 140, "qty_reserved": 12}]
        self.error = error
        self.statements = []

    @contextmanager
    def connect(self):
        yield self

    def execute(self, statement, params=None):
        if self.error:
            raise self.error
        self.statements.append((str(statement), params or {}))
        return FakeResult(self.rows)


@pytest.fixture
def engine(monkeypatch):
    fake = FakeEngine()
    monkeypatch.setattr(ai_tools, "readonly_engine", fake)
    return fake


def mock_client(monkeypatch, handler):
    """Make ai_tools.make_client() return a client whose requests go to handler(request) -> httpx.Response."""
    original = ai_tools.make_client

    def make():
        real = original()
        return httpx.Client(base_url=real.base_url, headers=real.headers,
                            timeout=real.timeout, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(ai_tools, "make_client", make)


def test_example_stock_level_happy_path(engine):
    """An example of using the helpers. It passes on the seeded module: the demo works. Your tests must not."""
    result = ai_tools.get_stock_level({"sku": "HX-200", "warehouse": "Rotterdam"})

    assert result["levels"] == [{"warehouse": "Rotterdam", "qty_on_hand": 140, "qty_reserved": 12}]
    assert len(engine.statements) == 1

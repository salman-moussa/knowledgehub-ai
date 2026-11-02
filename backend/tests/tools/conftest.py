"""Fixtures for the tool tests (Lab 08): a scripted fake LLM, users without a database, and the inventory database."""

from collections.abc import Callable, Iterator
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url

from app import db as app_db
from app.config import get_settings
from app.models import User
from app.services.llm import LLMResult
from app.services.tools import inventory


class ScriptedLLM:
    """Stands in for llm.chat in dispatcher.run(chat=...): returns .results in order.

    While more than one result is left it pops the first; the last result is returned again and again
    (so one tool-call result makes the model "always" ask for tools). Every call is recorded in .calls as
    {"messages": [...], "tools": [...]}.
    """

    def __init__(self, results: list[LLMResult] | None = None) -> None:
        self.results: list[LLMResult] = list(results or [])
        self.calls: list[dict[str, Any]] = []

    def __call__(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None,
                 **kwargs: Any) -> LLMResult:
        self.calls.append({"messages": list(messages), "tools": tools})
        return self.results.pop(0) if len(self.results) > 1 else self.results[0]


@pytest.fixture
def scripted_llm() -> ScriptedLLM:
    return ScriptedLLM()


MakeRoleUser = Callable[..., User]


@pytest.fixture
def role_user() -> MakeRoleUser:
    """role_user("editor") -> a User with that role, not stored (registry and dispatcher tests need no database)."""

    def _make(role: str = "employee") -> User:
        return User(id=uuid4(), email=f"{role}-{uuid4().hex[:6]}@meridian.example", role=role, department=None)

    return _make


@pytest.fixture(scope="session")
def inventory_engine(db_engine: Engine) -> Iterator[Engine]:
    """The test database with the inventory seed, seen through the read-only role (kh_readonly).

    Loads data/seed/inventory.sql into the test database once per run (scripts/load_inventory.py; it also creates
    the role from READONLY_DATABASE_URL if it is missing). Same connection options as app.db.readonly_engine.
    """
    from scripts.load_inventory import load_inventory

    readonly_url = get_settings().readonly_database_url
    load_inventory(db_engine.url.render_as_string(hide_password=False), readonly_url)
    readonly = make_url(readonly_url)
    engine = create_engine(
        db_engine.url.set(username=readonly.username, password=readonly.password),
        pool_pre_ping=True,
        connect_args=app_db.READONLY_CONNECT_ARGS,
    )
    yield engine
    engine.dispose()


@pytest.fixture
def readonly_db(inventory_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Engine:
    """Point the inventory tools (and app.db.readonly_engine) at the test database; returns that engine."""
    monkeypatch.setattr(app_db, "readonly_engine", inventory_engine)
    monkeypatch.setattr(inventory, "readonly_engine", inventory_engine)
    return inventory_engine

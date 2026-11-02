"""Inventory tool handlers (Lab 08 step 5, prompt F1) against the seeded test database, through kh_readonly."""

from contextlib import contextmanager

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, OperationalError

from app.services.tools import inventory
from app.services.tools.errors import ToolError
from app.services.tools.inventory import OrderArgs, StockArgs

pytestmark = [pytest.mark.lab08, pytest.mark.db]


def test_stock_level_all_and_one_warehouse(readonly_db) -> None:
    everywhere = inventory.get_stock_level(StockArgs(sku="HX-200"), user=None)
    rotterdam = inventory.get_stock_level(StockArgs(sku="HX-200", warehouse="Rotterdam"), user=None)

    assert everywhere["sku"] == "HX-200" and everywhere["name"] == "HX-200 Half-Mask Respirator"
    assert [level["warehouse"] for level in everywhere["levels"]] == ["Casablanca", "Lisbon", "Rotterdam"]
    [level] = rotterdam["levels"]
    assert (level["qty_on_hand"], level["qty_reserved"], level["qty_available"]) == (140, 12, 128)
    assert level["updated_at"].startswith("2026-10-19T07:15:32")
    assert set(rotterdam) == {"sku", "name", "levels"}
    assert "unit_price_eur" not in str(everywhere)


def test_unknown_sku_not_found(readonly_db) -> None:
    with pytest.raises(ToolError) as err:
        inventory.get_stock_level(StockArgs(sku="ZZ-999"), user=None)

    assert err.value.code == "not_found"


def test_order_status(readonly_db) -> None:
    order = inventory.get_order_status(OrderArgs(order_id=10452), user=None)

    assert order == {"order_id": 10452, "sku": "HX-200", "qty": 40, "status": "shipped",
                     "created_at": "2026-10-16T09:12:00+00:00"}
    with pytest.raises(ToolError) as err:
        inventory.get_order_status(OrderArgs(order_id=99), user=None)
    assert err.value.code == "not_found"


def test_db_outage_is_typed_error(monkeypatch) -> None:
    class DownEngine:
        @contextmanager
        def connect(self):
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))
            yield

    monkeypatch.setattr(inventory, "readonly_engine", DownEngine())

    with pytest.raises(ToolError) as err:
        inventory.get_order_status(OrderArgs(order_id=10452), user=None)

    assert err.value.code == "data_unavailable"
    assert err.value.message == "The inventory database is not responding."


def test_readonly_role_cannot_write_or_read_app_tables(readonly_db) -> None:
    with readonly_db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM inventory.products")).scalar_one() == 60
    for statement in ("DELETE FROM inventory.orders", "SELECT email FROM public.users"):
        with readonly_db.connect() as conn, pytest.raises(DBAPIError):
            conn.execute(text(statement))
    assert inventory.readonly_engine is readonly_db  # the tools use this engine, not the main one

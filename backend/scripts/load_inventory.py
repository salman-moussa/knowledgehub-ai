"""Create the read-only role and load the Meridian live business data for the tools (Session 8).

From backend/:  uv run python scripts/load_inventory.py

1. Creates the login role named in READONLY_DATABASE_URL (kh_readonly) with that URL's password, if it is missing.
2. Runs data/seed/inventory.sql as the DATABASE_URL user. The file drops and recreates schema `inventory`
   (60 products, 3 warehouses, 180 stock rows, 500 orders) and grants kh_readonly SELECT on it, nothing else.
Development data only (APP_ENV=development). The tests load the same data into their own database.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so `app` imports when run as a script

import psycopg  # noqa: E402
from psycopg import sql  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from app.config import REPO_ROOT, get_settings  # noqa: E402

INVENTORY_SQL = REPO_ROOT / "data" / "seed" / "inventory.sql"
COUNT_SQL = """
    SELECT (SELECT count(*) FROM inventory.products), (SELECT count(*) FROM inventory.warehouses),
           (SELECT count(*) FROM inventory.stock), (SELECT count(*) FROM inventory.orders)
"""


def libpq_url(url: str) -> str:
    """postgresql+psycopg://... (SQLAlchemy) -> postgresql://... (psycopg)."""
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


def load_inventory(database_url: str, readonly_url: str) -> tuple[int, int, int, int]:
    """Create the read-only role if needed, run inventory.sql, return the row counts of the four tables."""
    readonly = make_url(readonly_url)
    with psycopg.connect(libpq_url(database_url), autocommit=True) as conn:
        if conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (readonly.username,)).fetchone() is None:
            conn.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(readonly.username or ""), sql.Literal(readonly.password)
                )
            )
        conn.execute(INVENTORY_SQL.read_text(encoding="utf-8"))  # type: ignore[arg-type]  # our own seed file
        row = conn.execute(COUNT_SQL).fetchone()
    assert row is not None
    return row[0], row[1], row[2], row[3]


def main() -> int:
    settings = get_settings()
    if settings.app_env != "development":
        print(f"Refused: APP_ENV is {settings.app_env!r}; this script replaces schema inventory (development only).")
        return 1
    products, warehouses, stock, orders = load_inventory(settings.database_url, settings.readonly_database_url)
    print(f"inventory loaded: products={products} warehouses={warehouses} stock={stock} orders={orders}")
    print(f"read-only role: {make_url(settings.readonly_database_url).username} (SELECT on schema inventory only)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

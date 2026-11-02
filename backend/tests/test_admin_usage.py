"""GET /api/admin/usage (Lab 10 homework, Prompt F.1): roles, aggregation per user per UTC day, p95, range rules.

The tests insert their own conversations and messages with fixed timestamps in March 2026, so the numbers are exact.
"""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.models import Conversation, Message, User
from tests.conftest import as_user

pytestmark = pytest.mark.db

URL = "/api/admin/usage"
MARCH = {"from_date": "2026-03-01", "to_date": "2026-03-07"}


def add_messages(db, user: User, kb_id, rows: list[tuple[datetime, int, int, int, str]]) -> None:
    """rows: (created_at, tokens_in, tokens_out, latency_ms, cost_usd) of assistant messages, plus one user message."""
    conversation = Conversation(user_id=user.id, kb_id=kb_id, title="usage test")
    db.add(conversation)
    db.flush()
    db.add(Message(conversation_id=conversation.id, role="user", content="secret question about salaries",
                   created_at=rows[0][0]))
    for created_at, tokens_in, tokens_out, latency_ms, cost in rows:
        db.add(Message(conversation_id=conversation.id, role="assistant", content="secret answer text",
                       tokens_in=tokens_in, tokens_out=tokens_out, latency_ms=latency_ms, cost_usd=Decimal(cost),
                       created_at=created_at))
    db.flush()


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 3, day, hour, minute, tzinfo=UTC)


@pytest.mark.parametrize(("user", "status"), [("admin", 200), ("editor", 403), ("employee", 403), (None, 401)])
def test_only_admins(client, db, users, user, status) -> None:
    headers = as_user(users[user]) if user else {}

    assert client.get(URL, params=MARCH, headers=headers).status_code == status


def test_aggregates_per_user_per_utc_day(client, db, users, kb_general) -> None:
    employee, editor = users["employee"], users["editor"]
    add_messages(db, employee, kb_general, [
        (at(2, 9), 1000, 100, 800, "0.000140"),
        (at(2, 23, 30), 2000, 200, 1200, "0.000280"),   # 23:30 UTC is still 2 March
        (at(3, 0, 10), 500, 50, 400, "0.000070"),       # 00:10 UTC is 3 March
    ])
    add_messages(db, editor, kb_general, [(at(3, 12), 3000, 300, 2000, "0.000420")])
    add_messages(db, editor, kb_general, [(at(8, 1), 9999, 999, 9999, "0.009999")])  # outside the range

    response = client.get(URL, params=MARCH, headers=as_user(users["admin"]))

    assert response.status_code == 200
    body = response.json()
    rows = [(r["day"], r["email"], r["requests"], r["tokens_in"], r["tokens_out"], r["cost_usd"])
            for r in body["rows"]]
    assert rows == [  # newest day first, then highest cost
        ("2026-03-03", "editor@meridian.example", 1, 3000, 300, 0.00042),
        ("2026-03-03", "employee@meridian.example", 1, 500, 50, 0.00007),
        ("2026-03-02", "employee@meridian.example", 2, 3000, 300, 0.00042),
    ]
    assert body["rows"][2]["latency_ms_avg"] == 1000.0
    totals = body["totals"]
    assert [totals[k] for k in ("requests", "tokens_in", "tokens_out", "cost_usd")] == [4, 6500, 650, 0.00091]
    assert totals["latency_ms_avg"] == 1100.0
    assert body["note"] == "Cost is estimated from configured rates; the gateway spend report is authoritative."
    assert "secret" not in response.text  # aggregates only, never message content

    one_user = client.get(URL, params={**MARCH, "user_id": str(editor.id)}, headers=as_user(users["admin"])).json()
    assert [r["email"] for r in one_user["rows"]] == ["editor@meridian.example"]


def test_p95_latency(client, db, users, kb_general) -> None:
    latencies = range(100, 2001, 100)  # 100, 200, ..., 2000 ms
    add_messages(db, users["employee"], kb_general, [(at(4, 10), 10, 1, ms, "0.000001") for ms in latencies])

    body = client.get(URL, params=MARCH, headers=as_user(users["admin"])).json()

    [row] = body["rows"]
    assert row["latency_ms_avg"] == 1050.0
    assert row["latency_ms_p95"] == 1905.0  # percentile_cont: 1900 + 0.05 * (2000 - 1900)
    assert body["totals"]["latency_ms_p95"] == 1905.0


@pytest.mark.parametrize("params", [
    {"from_date": "2026-01-01", "to_date": "2026-04-03"},   # 93 days
    {"from_date": "2026-03-07", "to_date": "2026-03-01"},   # to_date before from_date
])
def test_range_validation(client, db, users, params) -> None:
    response = client.get(URL, params=params, headers=as_user(users["admin"]))

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_range"


def test_92_days_is_allowed(client, db, users) -> None:
    params = {"from_date": "2026-01-01", "to_date": "2026-04-02"}

    assert client.get(URL, params=params, headers=as_user(users["admin"])).status_code == 200

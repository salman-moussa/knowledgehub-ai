"""Admin-only routes (Session 10). GET /api/admin/usage: tokens, cost and latency per user per day (Prompt F.1).

Counts the assistant messages of conversations (they carry tokens_in, tokens_out, latency_ms and cost_usd).
Answers that are not stored (POST /api/rag/answer, /api/chat/stream), embeddings and judge calls appear only in
the gateway's spend report, which stays the source of truth for cost.
"""

import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.schemas import UsageReport, UsageRow, UsageTotals
from app.services.security import rbac

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin", tags=["admin"])

MAX_RANGE_DAYS = 92
NOTE = "Cost is estimated from configured rates; the gateway spend report is authoritative."

# Days are calendar days in UTC: [from_date 00:00 UTC, to_date + 1 day 00:00 UTC), so the last day counts once.
FILTER = """
    FROM messages m
    JOIN conversations c ON c.id = m.conversation_id
    JOIN users u ON u.id = c.user_id
    WHERE m.role = 'assistant'
      AND m.created_at >= CAST(:from_date AS timestamp) AT TIME ZONE 'UTC'
      AND m.created_at < (CAST(:to_date AS timestamp) + interval '1 day') AT TIME ZONE 'UTC'
      AND (CAST(:user_id AS uuid) IS NULL OR c.user_id = CAST(:user_id AS uuid))
"""
AGGREGATES = """
    count(*) AS requests,
    COALESCE(sum(m.tokens_in), 0) AS tokens_in,
    COALESCE(sum(m.tokens_out), 0) AS tokens_out,
    COALESCE(sum(m.cost_usd), 0) AS cost_usd,
    COALESCE(avg(m.latency_ms), 0) AS latency_ms_avg,
    COALESCE(percentile_cont(0.95) WITHIN GROUP (ORDER BY m.latency_ms), 0) AS latency_ms_p95
"""
# Constant SQL text built from the two constants above; every value is a bind parameter.
ROWS_SQL = text(f"""
    SELECT date_trunc('day', m.created_at AT TIME ZONE 'UTC')::date AS day, c.user_id, u.email, {AGGREGATES}
    {FILTER}
    GROUP BY 1, 2, 3
    ORDER BY day DESC, cost_usd DESC
""")
TOTALS_SQL = text(f"SELECT {AGGREGATES} {FILTER}")


def _numbers(row: Any) -> dict[str, Any]:
    return {
        "requests": row.requests, "tokens_in": row.tokens_in, "tokens_out": row.tokens_out,
        "cost_usd": float(row.cost_usd), "latency_ms_avg": round(float(row.latency_ms_avg), 1),
        "latency_ms_p95": round(float(row.latency_ms_p95), 1),
    }


@router.get("/usage", response_model=UsageReport)
def usage(
    from_date: date | None = None,
    to_date: date | None = None,
    user_id: UUID | None = None,
    db: Session = Depends(get_db),
    admin: User = Depends(rbac.require_role("admin")),
) -> UsageReport:
    """Admins only. Default range: the last 7 days (UTC), today included."""
    to_date = to_date or datetime.now(UTC).date()
    from_date = from_date or to_date - timedelta(days=6)
    if to_date < from_date or (to_date - from_date).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(422, detail={"code": "invalid_range",
                                         "message": f"Use a range of 1 to {MAX_RANGE_DAYS} days, from_date first."})
    params = {"from_date": from_date, "to_date": to_date, "user_id": user_id}
    rows = db.execute(ROWS_SQL, params).all()
    totals = db.execute(TOTALS_SQL, params).one()
    # Who asked for which range; never the result rows.
    logger.info("usage_report", extra={"admin_id": str(admin.id), "from_date": from_date.isoformat(),
                                       "to_date": to_date.isoformat(), "user_filter": user_id is not None})
    return UsageReport(
        from_date=from_date,
        to_date=to_date,
        rows=[UsageRow(day=r.day, user_id=r.user_id, email=r.email, **_numbers(r)) for r in rows],
        totals=UsageTotals(**_numbers(totals)),
        note=NOTE,
    )

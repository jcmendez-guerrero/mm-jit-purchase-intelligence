"""T148/T151 (inventory part): how fresh each projected source is, for an admin; and what any screen can say about the ERP data (feature 023). Read-only, no row data."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from db.tables import agg_daily_kpis, products, stock_movements, stock_snapshots, sync_status
from fastapi import APIRouter, Depends, FastAPI
from mmi_common.time import utc_now
from sqlalchemy import case, func, select
from sqlalchemy.engine import Connection

REPORT_OVERDUE = timedelta(hours=30)          # a collection runs every night; the web's REPORT_OVERDUE_HOURS is the same limit


def _utc(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)          # stored as UTC; some engines drop the zone


def _iso(ts: datetime | None) -> str | None:
    return None if ts is None else _utc(ts).isoformat()


def build_status_router(app: FastAPI, conn_dep: Callable[..., Connection]) -> APIRouter:
    require: Callable[..., Any] = app.state.require_roles
    router = APIRouter(prefix="/status")

    @router.get("/sources")
    def sources(conn: Connection = Depends(conn_dep), _p: Any = Depends(require("admin"))) -> dict[str, Any]:
        day, snaps = conn.execute(select(func.max(stock_snapshots.c.snapshot_date), func.count()).select_from(stock_snapshots)).one()
        latest, rows, quarantined = conn.execute(select(func.max(stock_movements.c.created_at_utc), func.count(),
                                                        func.coalesce(func.sum(case((stock_movements.c.quarantined.is_(True), 1), else_=0)), 0)).select_from(stock_movements)).one()
        refreshed = conn.execute(select(func.max(agg_daily_kpis.c.refreshed_at))).scalar()
        return {"stock_snapshots": {"latest_day": day.isoformat() if day else None, "rows": int(snaps)},
                "movements": {"rows": int(rows), "quarantined": int(quarantined or 0), "latest_at": _iso(latest)},
                "aggregates": {"refreshed_at": _iso(refreshed)},
                "sync": [{"kind": r.kind, "state": r.state, "reason": r.reason, "last_run_at": _iso(r.last_run_at),
                          "last_success_at": _iso(r.last_success_at), "processed": r.processed, "expected": r.expected, "stored": r.stored,
                          "known": r.known, "in_review": r.in_review, "first_load_done": r.first_load_done}
                         for r in conn.execute(select(sync_status).order_by(sync_status.c.kind)).all()]}

    @router.get("/data")
    def data(conn: Connection = Depends(conn_dep), _p: Any = Depends(require())) -> dict[str, Any]:
        """data_status.v1; the order of the rules is part of the contract (specs/023-first-real-data-visible/data-model.md)."""
        rows = conn.execute(select(sync_status)).all()
        last_report = max((_utc(r.last_run_at) for r in rows), default=None)
        if last_report is None:
            state = "complete" if conn.execute(select(products.c.external_id).limit(1)).first() else "never"          # loaded without the collection
        elif utc_now() - last_report > REPORT_OVERDUE or any(r.state in ("failed", "blocked") for r in rows):
            state = "failing"
        else:
            state = "complete" if all(r.first_load_done for r in rows) else "loading"
        return {"state": state, "as_of": _iso(min((_utc(r.last_success_at) for r in rows if r.last_success_at), default=None))}

    return router

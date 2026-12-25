"""Feature 022: apply ``siweb.sync.status.v1`` to ``sync_status`` and ``sync_issues`` (rules in data-model.md)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from db.tables import sync_issues, sync_status, variants
from sqlalchemy import delete, func, insert, select
from sqlalchemy.engine import Connection

from projections.apply import NO_STOCK_FIGURE
from projections.issues import open_issue, resolve

STATUS_COLUMNS = ("state", "reason", "processed", "expected", "stored", "known", "in_review", "first_load_done")


def _ts(value: str | None) -> datetime | None:
    return None if value is None else datetime.fromisoformat(value.replace("Z", "+00:00"))


def apply_status(conn: Connection, doc: dict[str, Any]) -> bool:
    """Returns False for an event older than the stored one; parts of the same run (same ``run_at``) are all applied."""
    run_at = _ts(doc["run_at"])
    stored = conn.execute(select(func.max(sync_status.c.last_run_at))).scalar()
    if stored is not None and run_at < (stored if stored.tzinfo else stored.replace(tzinfo=UTC)):
        return False
    for k in doc["kinds"]:
        before = conn.execute(select(sync_status.c.last_success_at, sync_status.c.first_load_done).where(sync_status.c.kind == k["kind"])).first()
        conn.execute(delete(sync_status).where(sync_status.c.kind == k["kind"]))
        values = {c: k[c] for c in STATUS_COLUMNS}
        values["first_load_done"] = bool(k["first_load_done"] or (before and before.first_load_done))   # never returns to false
        conn.execute(insert(sync_status).values(kind=k["kind"], last_run_at=run_at,
                                                last_success_at=_ts(k["last_success_at"]) or (before.last_success_at if before else None),
                                                cycle_started_at=_ts(k["cycle_started_at"]), **values))
    services = set(conn.execute(select(variants.c.external_id).where(variants.c.is_service)).scalars())
    for i in doc["issues"]:                       # first, so an issue seen in this run is never closed by its own cycle
        if i["code"] in NO_STOCK_FIGURE and i.get("variant_id") in services:
            continue                              # the connector cannot tell a service from the stock detail
        open_issue(conn, i["kind"], i["entity"], i["external_id"], i["code"], i.get("variant_id"), at=run_at)
    for k in doc["kinds"]:                        # a complete cycle that started after an issue was last seen: the item is fine or gone
        cycle = _ts(k["cycle_started_at"])
        if k["state"] == "committed" and cycle is not None:
            resolve(conn, sync_issues.c.kind == k["kind"], sync_issues.c.last_seen_at < cycle, sync_issues.c.code != "stock_mismatch",
                    sync_issues.c.entity != "movement", at=run_at)         # a rejected movement is read once: later cycles say nothing about it
    return True

"""T042: publish siweb.sync.completed.v1 through the transactional outbox; feature 022 adds siweb.sync.status.v1."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta
from typing import Any

from db.tables import outbox, sync_checkpoints, sync_runs
from mmi_common.bus import new_envelope
from mmi_common.outbox import enqueue
from sqlalchemy import select
from sqlalchemy.engine import Connection
from storage.blob import BlobStore
from sync.raw_store import DEFAULT_RETENTION_DAYS, RawPayload

EVENT_TYPE = "siweb.sync.completed.v1"
STATUS_EVENT = "siweb.sync.status.v1"
SUBSCRIPTIONS = {EVENT_TYPE: ["inventory-in", "procurement-in"],   # procurement reads only the supplier-cost kind
                 STATUS_EVENT: ["inventory-in"]}
SYNC_KINDS = ("warehouses", "products", "variants", "movements", "lots", "supplier_costs")
MAX_ISSUES = 500
DEFAULT_REASON = {"partial": "budget", "failed": "error"}


def publish_sync_completed(conn: Connection, run_id: str, raw: RawPayload, correlation_id: str) -> dict:
    """Insert in the caller's transaction so the event exists if and only if the run committed."""
    envelope = new_envelope(EVENT_TYPE, run_id, raw.data, raw.uri, correlation_id)
    enqueue(conn, outbox, envelope)
    return envelope


def _iso(dt: datetime | None) -> str | None:
    return None if dt is None else (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).isoformat()


def _cycle_processed(last: Any) -> int | None:
    """The whole cycle, not its last run; a list read whole in one run has only that run."""
    if last is None:
        return None
    return last.counts_fetched if last.cycle_processed is None else last.cycle_processed


def kind_states(conn: Connection, reasons: dict[str, str]) -> list[dict[str, Any]]:
    """State of every kind from the stored runs and checkpoints; ``reasons`` overrides the default reason of this run."""
    out = []
    for kind in SYNC_KINDS:
        runs = conn.execute(select(sync_runs).where(sync_runs.c.kind == kind).order_by(sync_runs.c.started_at.desc())).all()
        last = runs[0] if runs else None
        ok = [r for r in runs if r.status == "committed"]
        cursor = conn.execute(select(sync_checkpoints.c.backfill_cursor).where(sync_checkpoints.c.kind == kind)).scalar() or {}
        forced = {"token_rejected": "failed", "error": "failed", "contract_drift": "failed", "check_required": "blocked"}
        state = forced.get(reasons.get(kind, ""), last.status if last else "never")
        processed = cursor.get("processed") if cursor else _cycle_processed(last)
        expected = (cursor.get("total") or cursor.get("siweb_total")) if cursor else (last.siweb_total if last else None)
        out.append({
            "kind": kind, "state": state, "reason": reasons.get(kind) or DEFAULT_REASON.get(state),
            "last_success_at": _iso(max((r.finished_at or r.started_at for r in ok), default=None)),
            "cycle_started_at": cursor.get("cycle_started_at") or _iso((last.cycle_started_at or last.started_at) if last else None),
            "processed": processed, "expected": expected,
            "stored": last.counts_stored if last else 0, "in_review": last.counts_errors if last else 0,
            "known": max(0, last.counts_fetched - last.counts_stored - last.counts_errors) if last else 0,
            "first_load_done": any(r.reconciled for r in ok),
        })
    return out


def publish_status(conn: Connection, store: BlobStore, run_id: str, run_at: datetime, reasons: dict[str, str],
                   issues: list[dict[str, Any]], correlation_id: str, retention_days: int = DEFAULT_RETENTION_DAYS) -> int:
    """One event per 500 issues, all with the same ``run_at`` and kinds, so none is left out. Returns the number of parts."""
    kinds = kind_states(conn, reasons)
    parts = max(1, math.ceil(len(issues) / MAX_ISSUES))
    for n in range(parts):
        doc = {"run_at": _iso(run_at), "part": n + 1, "parts": parts, "kinds": kinds, "issues": issues[n * MAX_ISSUES:(n + 1) * MAX_ISSUES]}
        data = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
        # shortcut: status payloads are not in raw_payload_index (it needs a sync run); the storage lifecycle rule deletes them
        uri = store.put(f"raw/status/{run_at:%Y/%m/%d}/{run_id}-{n + 1}.json", data, run_at + timedelta(days=retention_days))
        enqueue(conn, outbox, new_envelope(STATUS_EVENT, f"{run_id}-{n + 1}", data, uri, correlation_id))
    return parts

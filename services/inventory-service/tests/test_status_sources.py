"""T148 (inventory part): data freshness per source, read by the admin status screen."""

from datetime import UTC, date, datetime

from conftest import auth
from db.tables import agg_daily_kpis, stock_movements, stock_snapshots
from sqlalchemy import insert


def test_reports_nothing_for_an_empty_store(client):
    body = client.get("/status/sources", headers=auth("admin")).json()
    assert body["stock_snapshots"] == {"latest_day": None, "rows": 0}
    assert body["movements"]["rows"] == 0 and body["movements"]["latest_at"] is None
    assert body["aggregates"]["refreshed_at"] is None


def test_reports_latest_days_counts_and_quarantine(client, engine):
    t = datetime(2026, 11, 3, 9, 0, tzinfo=UTC)
    with engine.begin() as c:
        c.execute(insert(stock_snapshots).values(variant_id=1, warehouse_id=1, snapshot_date=date(2026, 11, 3), on_hand=2, available=2, reserved=0))
        c.execute(insert(stock_snapshots).values(variant_id=1, warehouse_id=1, snapshot_date=date(2026, 11, 2), on_hand=2, available=2, reserved=0))
        for i, q in enumerate((False, True)):
            c.execute(insert(stock_movements).values(external_id=i + 1, created_at_utc=t, created_at_raw="x", variant_id=1, warehouse_id=1, quantity=1,
                                                     reason="purchase_receipt", has_note=False, quarantined=q))
        c.execute(insert(agg_daily_kpis).values(day=date(2026, 11, 3), inventory_value=0, refreshed_at=t))
    body = client.get("/status/sources", headers=auth("admin")).json()
    assert body["stock_snapshots"] == {"latest_day": "2026-11-03", "rows": 2}
    assert body["movements"] == {"rows": 2, "quarantined": 1, "latest_at": t.isoformat()}
    assert body["aggregates"]["refreshed_at"] == t.isoformat()


def test_is_admin_only(client):
    assert client.get("/status/sources").status_code == 401
    assert client.get("/status/sources", headers=auth("viewer")).status_code == 403


# --- feature 022 (T075): the collection state of the six kinds ---------------------------------------------------------

from projections.status import apply_status  # noqa: E402

KINDS = ["warehouses", "products", "variants", "movements", "lots", "supplier_costs"]


def kind(name, state="committed", reason=None, success="2026-12-20T02:00:00+00:00", first=True):
    return {"kind": name, "state": state, "reason": reason, "last_success_at": success, "cycle_started_at": None,
            "processed": 10, "expected": 20, "stored": 9, "known": 0, "in_review": 1, "first_load_done": first}


def event(run_at, kinds):
    return {"run_at": run_at, "part": 1, "parts": 1, "kinds": kinds, "issues": []}


def test_sync_lists_the_six_kinds_with_blocked_ones_and_the_new_reasons(client, engine):
    assert client.get("/status/sources", headers=auth("admin")).json()["sync"] == []
    kinds = [kind(k) for k in KINDS]
    kinds[0] = kind("warehouses", "blocked", "check_required", success=None, first=False)
    kinds[3] = kind("movements", "partial", "few_rows")
    kinds[4] = kind("lots", "failed", "contract_drift")
    with engine.begin() as c:
        apply_status(c, event("2026-12-20T03:00:00+00:00", kinds))
    rows = {r["kind"]: r for r in client.get("/status/sources", headers=auth("admin")).json()["sync"]}
    assert set(rows) == set(KINDS)
    assert (rows["warehouses"]["state"], rows["warehouses"]["reason"]) == ("blocked", "check_required")
    assert rows["movements"]["reason"] == "few_rows" and rows["lots"]["reason"] == "contract_drift"
    assert set(rows["products"]) == {"kind", "state", "reason", "last_run_at", "last_success_at", "processed", "expected", "stored",
                                     "known", "in_review", "first_load_done"}
    assert rows["products"]["last_run_at"] == "2026-12-20T03:00:00+00:00" and rows["products"]["processed"] == 10


def test_a_failure_keeps_the_last_success_and_the_first_load_never_returns_to_false(client, engine):
    with engine.begin() as c:
        apply_status(c, event("2026-12-20T03:00:00+00:00", [kind("variants")]))
        apply_status(c, event("2026-12-21T03:00:00+00:00", [kind("variants", "failed", "token_rejected", success=None, first=False)]))
    row = client.get("/status/sources", headers=auth("admin")).json()["sync"][0]
    assert row["state"] == "failed" and row["last_success_at"] == "2026-12-20T02:00:00+00:00" and row["first_load_done"] is True

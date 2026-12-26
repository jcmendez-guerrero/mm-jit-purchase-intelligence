"""Loads the synthetic dashboard reference dataset into the inventory database of a local stack (feature 014, T006).

Synthetic data only: the data is `packages/testing/fixtures/dashboard_reference/dataset.json`, mapped to tables by the same function the service tests use, so the figures
on screen equal the documented totals in TOTALS.md. The script refuses any host that is not this machine, and refuses a database that already holds products, so it can
never mix the fixture with data collected from the ERP or loaded from real exports.

    uv run python scripts/live-stack/seed.py --database-url postgresql+psycopg://inventory_svc:dev-only-local@127.0.0.1:55432/mmi

``--large`` loads the large synthetic dataset instead (feature 023: 10,000 products and 1,096 days) with the same refusals; ``--bff-database-url`` adds its 50,000 access-audit
entries to the gateway's database.
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

if TYPE_CHECKING:
    from generator import Dataset
    from sqlalchemy.engine import Engine

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "packages" / "contracts" / "python"), str(ROOT / "services" / "inventory-service" / "src"), str(ROOT / "services" / "inventory-service" / "tests"),
                str(ROOT / "packages" / "testing" / "src")]

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", ""}


class SeedRefused(Exception):
    pass


def _refuse_other_hosts(url: str) -> None:
    host = urlparse(url).hostname or ""
    if url.split(":", 1)[0].startswith("postgresql") and host not in LOCAL_HOSTS:
        raise SeedRefused(f"refusing host {host!r}: the reference dataset is loaded only into a database on this machine")


def _empty_inventory(url: str, create_tables: bool) -> Engine:
    from db.tables import metadata, products
    from sqlalchemy import create_engine, func, select

    _refuse_other_hosts(url)
    engine = create_engine(url)
    if create_tables:
        metadata.create_all(engine)
    with engine.connect() as c:
        if c.execute(select(func.count()).select_from(products)).scalar_one():
            raise SeedRefused("the database already holds products: the fixture is never mixed with other data")
    return engine


def seed(url: str, create_tables: bool = False) -> dict[str, int]:
    """Seeds the database at ``url``. ``create_tables`` is for a throw-away SQLite database; a real stack gets its tables from the service migrations."""
    from dashboard.kpis import refresh_aggregates
    from reference_dataset import NOW, TODAY, seed_reference

    engine = _empty_inventory(url, create_tables)
    ds = seed_reference(engine)
    with engine.begin() as c:
        written = refresh_aggregates(c, TODAY, None, NOW)
    return {"variants": len(ds["variants"]), "lots": len(ds["lots"]), "aggregate_rows": written}


def _segments(ds: Dataset, now: datetime) -> list[dict[str, Any]]:
    """A plain classification for the synthetic data: ABC by share of the value sold, XYZ by how often a product sells. The service computes the real one from its stock history."""
    price = {v["id"]: v["price_cents"] for v in ds.variants}
    sold: dict[int, int] = defaultdict(int)
    days: dict[int, int] = defaultdict(int)
    for (vid, _wh, _day), qty in ds.truth["demand"].items():
        sold[vid] += max(qty, 0)
        days[vid] += 1
    ranked = sorted(price, key=lambda v: (-sold[v] * price[v], v))
    out = []
    for i, vid in enumerate(ranked):
        n = days[vid]
        out.append({"variant_id": vid, "abc": "A" if i < len(ranked) * 0.2 else "B" if i < len(ranked) * 0.5 else "C", "xyz": "X" if n > 100 else "Y" if n > 20 else "Z",
                    "pattern": "smooth" if n > 100 else "intermittent", "forecast_eligible": n > 20, "reason": "" if n > 20 else "too_sparse",
                    "metrics": {"value": sold[vid] * price[vid] / 100}, "computed_at": now, "run_id": "synthetic-large"})
    return out


def seed_large(url: str, bff_url: str | None = None, create_tables: bool = False, data: Dataset | None = None, audit: list[dict[str, Any]] | None = None) -> dict[str, int]:
    """The large synthetic dataset, with the refusals of ``seed``. Both hosts are checked before anything is written; ``data`` and ``audit`` let a test pass smaller ones."""
    from dashboard.kpis import refresh_aggregates
    from db.tables import (
        ALL_WAREHOUSES,
        UNASSIGNED_WAREHOUSE,
        demand_observations,
        lot_cost_projection,
        product_segments,
        products,
        stock_lots,
        stock_snapshots,
        variants,
        warehouses,
    )
    from generator.large import large_dataset
    from sqlalchemy import insert, text

    if bff_url:
        _refuse_other_hosts(bff_url)
    engine = _empty_inventory(url, create_tables)
    ds = data or large_dataset()
    today = ds.config.end_day
    now = datetime.combine(today, time(8), UTC)
    wh = lambda w: UNASSIGNED_WAREHOUSE if w is None else w                                 # noqa: E731
    family = {p["id"]: p["category"] for p in ds.products}
    service = {p["id"] for p in ds.products if p["product_type"] == "service"}
    untracked = {v["id"] for v in ds.variants if v["is_infinite_stock"] or v["product_id"] in service}
    stock: dict[tuple[int, int], list[int]] = {(v["id"], ALL_WAREHOUSES): [0, 0] for v in ds.variants if v["id"] not in untracked}
    lots = [lot for lot in ds.lots if lot["variant_id"] not in untracked]
    for lot in lots:
        for w in (ALL_WAREHOUSES, wh(lot["warehouse_id"])):
            level = stock.setdefault((lot["variant_id"], w), [0, 0])
            level[0] += lot["quantity"]
            level[1] += lot["allocated"]
    preferred = {pid: str(s["contact_id"]) for pid, rows in ds.suppliers.items() for s in rows if s["is_preferred"]}
    costs = {(m["variant_id"], m["batch_number"] or "-"): (preferred[m["product_id"]], Decimal(m["unit_cost_cents"]) / 100)
             for m in ds.movements if m["unit_cost_cents"] and m["product_id"] in preferred}
    demand: dict[tuple[int, int, str], int] = {(v, wh(w), d): max(qty, 0) for (v, w, d), qty in ds.truth["demand"].items()}
    stockouts = {(v, wh(w), d) for v, w, d in ds.truth["stockout_days"]}
    rows: list[tuple[Any, list[dict[str, Any]]]] = [
        (products, [{"external_id": p["id"], "name": p["name"], "status": "active", "missed_syncs": 0, "clinical_critical": p["id"] % 50 == 0, "family": family[p["id"]], "brand": p["brand"],
                     "vat_rate": p["vat_rate"], "product_type": p["product_type"]} for p in ds.products]),
        (variants, [{"external_id": v["id"], "product_id": v["product_id"], "sku": v["sku"], "name": v["name"], "pack_size": v["pack_size"], "uom": v["uom"], "reorder_point": v["reorder_point"],
                     "price": Decimal(v["price_cents"]) / 100, "is_service": v["product_id"] in service, "is_infinite_stock": v["is_infinite_stock"]} for v in ds.variants]),
        (warehouses, [{"external_id": UNASSIGNED_WAREHOUSE, "name": "Sin almacén", "is_unassigned": True}, *({"external_id": w["id"], "name": w["name"], "is_unassigned": False} for w in ds.warehouses)]),
        (stock_lots, [{"variant_id": lot["variant_id"], "warehouse_id": wh(lot["warehouse_id"]), "batch_number": lot["batch_number"],
                       "expiry_date": date.fromisoformat(lot["expiry_date"]) if lot["expiry_date"] else None, "quantity": lot["quantity"], "seen_at": now} for lot in lots]),
        (stock_snapshots, [{"variant_id": v, "warehouse_id": w, "snapshot_date": today, "on_hand": q, "available": q - a, "reserved": 0, "allocated": a} for (v, w), (q, a) in stock.items()]),
        (lot_cost_projection, [{"variant_id": v, "supplier_id": s, "lot": lot, "unit_cost": cost, "source": "confirmed_order", "updated_at": now} for (v, lot), (s, cost) in costs.items()]),
        (product_segments, _segments(ds, now)),
        (demand_observations, [{"variant_id": k[0], "warehouse_id": k[1], "day": date.fromisoformat(k[2]), "demand_qty": demand.get(k, 0), "censored": k in stockouts, "lineage": "movements"}
                               for k in sorted(demand.keys() | stockouts)]),
    ]
    with engine.begin() as c:
        for table, values in rows:
            c.execute(insert(table), values)
        written = refresh_aggregates(c, today, None, now)
    out = {"variants": len(ds.variants), "lots": len(lots), "demand_rows": len(rows[-1][1]), "aggregate_rows": written}
    with engine.begin() as c:
        c.execute(text("ANALYZE"))                                                          # the database plans its queries well at once, not after its next own round
    return {**out, "audit_entries": _seed_audit(bff_url, audit)} if bff_url else out


def _seed_audit(url: str, entries: list[dict[str, Any]] | None) -> int:
    """Appends the entries after the last one, so the hash chain stays whole. The table is read from the database: the gateway's ``db`` package has the name of inventory's."""
    from generator.large import GENESIS, audit_entries
    from sqlalchemy import MetaData, Table, create_engine, insert, select, text

    engine = create_engine(url)
    table = Table("audit_events", MetaData(), autoload_with=engine)
    with engine.begin() as c:
        tip = c.execute(select(table.c.hash).order_by(table.c.id.desc()).limit(1)).scalar() or GENESIS
        rows = entries if entries is not None else audit_entries(prev_hash=tip)
        c.execute(insert(table), rows)
    with engine.begin() as c:
        c.execute(text("ANALYZE"))
    return len(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--database-url", required=True)
    ap.add_argument("--large", action="store_true", help="load the large synthetic dataset (10,000 products, 1,096 days) instead of the reference one")
    ap.add_argument("--bff-database-url", help="with --large: the gateway's database, for 50,000 access-audit entries")
    args = ap.parse_args()
    if args.bff_database_url and not args.large:
        ap.error("--bff-database-url needs --large")
    try:
        out = seed_large(args.database_url, args.bff_database_url) if args.large else seed(args.database_url)
    except SeedRefused as exc:
        print(f"seed refused: {exc}", file=sys.stderr)
        return 2
    print(f"seeded the synthetic {'large' if args.large else 'reference'} dataset: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

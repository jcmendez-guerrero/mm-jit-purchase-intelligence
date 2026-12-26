"""Feature 023 (T070, SC-004): with 10,000 products every paged list answers a search, sort or page change in less than one second. Synthetic data."""

import gc
import time
from datetime import timedelta
from decimal import Decimal

import pytest
from conftest import auth
from db.tables import (
    ALL_WAREHOUSES,
    lot_cost_projection,
    portfolio_aggregate,
    product_segments,
    products,
    stock_lots,
    stock_movements,
    stock_snapshots,
    sync_issues,
    variants,
)
from reference_dataset import NOW, TODAY, freeze_clock
from sqlalchemy import insert

PRODUCTS = 10_000
BUDGET_SECONDS = 1.0


@pytest.fixture(autouse=True)
def only_its_own_garbage():
    """Sets aside what earlier tests left in memory: one garbage collection over it (0.4 s, 0.8 s in CI) fell on whichever list was being timed."""
    gc.collect()
    gc.freeze()
    yield
    gc.unfreeze()


@pytest.fixture
def big(engine, monkeypatch):
    freeze_clock(monkeypatch)
    ids = range(1, PRODUCTS + 1)
    with engine.begin() as c:
        c.execute(insert(products), [{"external_id": i, "name": "P", "status": "active", "missed_syncs": 0, "clinical_critical": i % 50 == 0, "family": f"Familia {i % 20}", "vat_rate": 21} for i in ids])
        c.execute(insert(variants), [{"external_id": i, "product_id": i, "sku": f"SYN-{i * 7919 % 10007:05d}", "name": f"Champú sintético número {i}", "reorder_point": 5} for i in ids])
        c.execute(insert(stock_snapshots), [{"variant_id": i, "warehouse_id": ALL_WAREHOUSES, "snapshot_date": TODAY, "on_hand": i % 6, "available": i % 6, "reserved": 0} for i in ids])
        c.execute(insert(stock_lots), [{"variant_id": i, "warehouse_id": 1, "batch_number": "L", "expiry_date": TODAY + timedelta(days=i % 60), "quantity": 5, "seen_at": NOW} for i in ids])
        c.execute(insert(lot_cost_projection), [{"variant_id": i, "supplier_id": f"sup-{i % 9}", "lot": "L", "unit_cost": Decimal(i % 97 + 1), "source": "confirmed_order", "updated_at": NOW} for i in ids])
        c.execute(insert(product_segments), [{"variant_id": i, "abc": "ABC"[i % 3], "xyz": "X", "pattern": "smooth", "forecast_eligible": True, "reason": "", "metrics": {"value": i % 97}, "computed_at": NOW, "run_id": "r"} for i in ids])
        c.execute(insert(portfolio_aggregate), [{"variant_id": i, "origin": "erp", "abc": "A", "xyz": "X", "pattern": "smooth", "intermittent": False, "eligibility": "pending"} for i in ids])
        c.execute(insert(stock_movements), [{"external_id": i, "created_at_utc": NOW - timedelta(minutes=i), "created_at_raw": "raw", "variant_id": i, "warehouse_id": 1, "quantity": -i % 9, "reason": "sale_shipment",
                                             "quarantined": True, "quarantine_codes": "unreferenced_sale"} for i in ids])
        c.execute(insert(sync_issues), [{"kind": "lots", "entity": "variant", "external_id": str(i), "code": "missing_stock", "variant_id": i, "first_seen_at": NOW, "last_seen_at": NOW - timedelta(minutes=i), "confirmed_at": NOW} for i in ids])
    if engine.dialect.name == "postgresql":
        with engine.begin() as c:
            c.exec_driver_sql("ANALYZE")
    return engine


CALLS = {
    "/risk/page": ("severity", {}, 3 * PRODUCTS),                                       # one stockout, one expiry and one record to review for each product
    "/review": ("created", {}, PRODUCTS),
    "/sync-issues": ("last_seen", {}, PRODUCTS),
    "/dashboard/drilldown": ("figure", {"kind": "inventory_value"}, PRODUCTS),
    "/quality/portfolio/products": ("sku", {"bucket": "class", "key": "AX"}, PRODUCTS),
}


def test_every_paged_list_and_the_product_search_answer_within_a_second(client, big):
    took = {}

    def timed(name, path, **params):
        t0 = time.perf_counter()
        r = client.get(path, params=params, headers=auth("buyer"))
        took[name] = time.perf_counter() - t0
        assert r.status_code == 200, r.text
        return r.json()

    timed("warm-up", "/risk/page")
    took.clear()
    for path, (sort, extra, total) in CALLS.items():
        assert timed(f"{path} first", path, page=1, **extra)["page_info"]["total"] == total
        assert timed(f"{path} sorted, last page", path, page=10_000, sort=sort, order="desc", **extra)["page_info"]["total"] == total
        assert 0 < timed(f"{path} search", path, page=1, q="numero 99", **extra)["page_info"]["total"] < total
    assert timed("search", "/products/search", q="numero 99")["total"] == 111
    print("paging timings (s):", {k: round(v, 2) for k, v in took.items()})
    slow = {k: round(v, 2) for k, v in took.items() if v >= BUDGET_SECONDS}
    assert slow == {}, f"over {BUDGET_SECONDS}s: {slow}"

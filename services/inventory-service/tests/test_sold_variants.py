"""Feature 022, phase 11 (T110, T113 to T115, T117): column limits, variants no longer sold, services and unlimited stock. Synthetic data only.
Run it also with MMI_TEST_DATABASE_URL: SQLite does not check lengths."""

import importlib.util
from datetime import timedelta
from pathlib import Path

import pytest
from classification.run import load_series
from conftest import auth
from dashboard.kpis import Filters, variant_scope
from db.tables import metadata, stock_snapshots, variants
from demand.rebuild import rebuild
from projections.status import apply_status
from risk.daily import evaluate_risks
from sqlalchemy import select
from test_late_and_defective_syncs import NIGHT, T, apply, lot, movement, product, value, variant
from test_sync_issues import doc, issue, open_issues

SHAPES = Path(__file__).resolve().parents[2] / "siweb-connector/src/contract/shapes.py"
TABLES = {"warehouses": "warehouses", "products": "products", "variants": "variants", "stock_levels": "stock_lots", "movements": "stock_movements"}
RENAMED = {"created_at": "created_at_raw"}


def risks(engine, kind, at=T):
    with engine.connect() as c:
        return {r["variant_id"] for r in evaluate_risks(c, as_of=at.date()) if r["risk_type"] == kind}


def exported(client):
    return {v["variant_id"] for v in client.get("/export/stock", headers=auth()).json()["variants"] if v["status"] == "active"}


# --- T110 ------------------------------------------------------------------------------------------------------------------

def test_the_connector_lets_through_only_what_the_columns_hold(engine):
    import sys
    spec = importlib.util.spec_from_file_location("connector_shapes", SHAPES)
    shapes = sys.modules["connector_shapes"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(shapes)
    longest = {k: {f: "x" * n for f, n in sizes.items()} for k, sizes in shapes.MAX_TEXT.items()}
    for kind, table in TABLES.items():
        for field, text in longest[kind].items():
            column = metadata.tables["products" if field == "product_name" else table].c["name" if field == "product_name" else RENAMED.get(field, field)]
            assert len(text) <= column.type.length, (kind, field)
    apply(engine, "warehouses", [{"id": 1, **longest["warehouses"]}])
    apply(engine, "products", [product(1, **longest["products"])])
    apply(engine, "variants", [variant(10, **longest["variants"]), variant(11, product_id=2, **longest["variants"])])
    apply(engine, "lots", [{**lot(10, 5), **longest["stock_levels"]}])
    apply(engine, "movements", [{**movement(1, 10, "2026-12-01T10:00:00Z", -1), **longest["movements"], "created_at": "2026-12-01T10:00:00Z"}])
    assert value(engine, variants.c.sku, variants.c.external_id == 10) == "x" * 60


# --- T113 ------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def catalogue(engine):
    apply(engine, "products", [product(1), product(2)])
    apply(engine, "variants", [variant(10, 0), variant(11, 0), variant(12, 0), variant(13, 0, product_id=2)])
    assert risks(engine, "stockout") == {10, 11, 12, 13}
    return engine


def test_an_inactive_variant_is_no_stockout_and_is_not_exported_until_it_is_active_again(client, catalogue):
    rows = [variant(10, 0, is_active=False), variant(11, 0, is_active=True), variant(12, 0), variant(13, 0, product_id=2)]
    apply(catalogue, "variants", rows, T + NIGHT)
    assert risks(catalogue, "stockout", T + NIGHT) == exported(client) == {11, 12, 13}
    apply(catalogue, "variants", [variant(10, 0), *rows[1:]], T + 2 * NIGHT)
    assert 10 in risks(catalogue, "stockout", T + 2 * NIGHT) & exported(client)


def test_a_variant_missing_from_three_complete_lists_is_no_longer_sold(client, catalogue):
    left = [variant(i, 0) for i in (10, 11)] + [variant(13, 0, product_id=2)]
    apply(catalogue, "lots", [{**lot(12, 3), "expiry_date": "2026-12-28"}], T)
    with catalogue.begin() as c:
        apply_status(c, doc([issue(12)]))
    apply(catalogue, "variants", left, T + NIGHT)
    apply(catalogue, "variants", left, T + 2 * NIGHT)
    assert 12 in risks(catalogue, "stockout") & risks(catalogue, "expiry") & exported(client)
    apply(catalogue, "variants", left, T + 3 * NIGHT)
    assert 12 not in risks(catalogue, "stockout") | risks(catalogue, "expiry") | exported(client)
    with catalogue.connect() as c:
        assert variant_scope(c, Filters()) == {10, 11, 13}
    assert not [i for i in open_issues(catalogue) if i[1] == "12"]
    apply(catalogue, "variants", [*left, variant(12, 0)], T + 4 * NIGHT)                       # it is back
    assert 12 in exported(client)


def test_only_a_complete_list_without_doubt_counts_as_missing(catalogue):
    for n, more in enumerate([{"reconciled": False}, {"rows_without_id": 1}, {"ids_in_review": [12]}] * 3, 1):
        apply(catalogue, "variants", [variant(i, 0) for i in (10, 11, 13)], T + n * NIGHT, **more)
    assert value(catalogue, variants.c.status, variants.c.external_id == 12) == "active"


def test_a_late_list_does_not_count_a_variant_as_missing(catalogue):
    for _ in range(4):
        apply(catalogue, "variants", [variant(10, 0)], T - NIGHT)
    assert value(catalogue, variants.c.missed_syncs, variants.c.external_id == 12) == 0


def test_the_variants_of_a_discontinued_product_are_not_sold(client, catalogue):
    for n in range(1, 4):
        apply(catalogue, "products", [product(1)], T + n * NIGHT)
    assert risks(catalogue, "stockout") == exported(client) == {10, 11, 12}


def test_an_inactive_variant_is_classified_as_discontinued(engine):
    apply(engine, "products", [product(1)])
    apply(engine, "movements", [movement(100, 10, "2026-12-01T10:00:00Z", 6, "initial_stock"), movement(101, 10, "2026-12-10T10:00:00Z", -1)])
    apply(engine, "variants", [variant(10, 5, is_active=False)])
    with engine.begin() as c:
        rebuild(c)
        assert [s.product_discontinued for s in load_series(c)] == [True]


# --- T114 ------------------------------------------------------------------------------------------------------------------

def test_a_service_without_a_stock_figure_is_not_a_problem(engine):
    apply(engine, "products", [product(1, product_type="service")])
    apply(engine, "variants", [variant(10, None)])
    with engine.begin() as c:
        apply_status(c, doc([issue(10)]))
    assert open_issues(engine) == set()


def test_becoming_a_service_closes_its_stock_issues_and_no_other(engine):
    apply(engine, "products", [product(1)])
    apply(engine, "variants", [variant(10, None)])
    with engine.begin() as c:
        apply_status(c, doc([issue(10), issue(10, "malformed_expiry")]))
    assert {i[2] for i in open_issues(engine)} == {"missing_stock", "unusable_stock_detail", "malformed_expiry"}
    apply(engine, "products", [product(1, product_type="service")], T + NIGHT)
    assert {i[2] for i in open_issues(engine)} == {"malformed_expiry"}


# --- T115 ------------------------------------------------------------------------------------------------------------------

def test_unlimited_stock_has_no_expiry_risk_and_no_warehouse_snapshot(engine):
    apply(engine, "products", [product(1)])
    apply(engine, "variants", [variant(10, None, is_infinite_stock=True), variant(11)])
    soon = (T + timedelta(days=5)).date().isoformat()
    apply(engine, "lots", [{**lot(10, 3), "expiry_date": soon}, {**lot(11, 5), "expiry_date": soon}])
    assert risks(engine, "expiry") == {11}
    with engine.connect() as c:
        assert set(c.execute(select(stock_snapshots.c.variant_id)).scalars()) == {11}


# --- T117 ------------------------------------------------------------------------------------------------------------------

def test_the_purchase_tax_rate_is_kept_and_an_absent_or_late_one_changes_nothing(engine):
    def rate():
        return float(value(engine, variants.c.erp_cost_vat_rate, variants.c.external_id == 10))

    apply(engine, "products", [product(1)])
    apply(engine, "variants", [variant(10)])
    detail = {"variant_id": 10, "product_id": 1}
    apply(engine, "lots", [], T + NIGHT, variant_details=[{**detail, "cost_tax_rate": "10"}])
    assert rate() == 10
    apply(engine, "lots", [], T, variant_details=[{**detail, "cost_tax_rate": "21"}])
    apply(engine, "lots", [], T + 2 * NIGHT, variant_details=[{**detail, "price_tax_rate": "21"}])
    assert rate() == 10

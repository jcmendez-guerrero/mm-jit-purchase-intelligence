"""Feature 022 (T027): unlimited-stock variants have no stock figure; a variant never measured is left out, not reported as 0."""

import json
from datetime import date, timedelta
from pathlib import Path

import jsonschema
import pytest
from conftest import auth
from db.tables import ALL_WAREHOUSES, stock_history, stock_snapshots
from demand.rebuild import rebuild
from projections.apply import apply_payload
from risk.daily import evaluate_risks
from sqlalchemy import insert, select

DTO = Path(__file__).resolve().parents[3] / "packages" / "contracts" / "dto"
TODAY = date(2026, 12, 20)
OLD = TODAY - timedelta(days=2)


def variant(vid, **kw):
    return {"id": vid, "product_id": 60, "sku": f"SYN-U{vid}", "name": "Variante", "is_infinite_stock": False, "total_on_hand": 3, **kw}


@pytest.fixture
def seeded(engine):
    with engine.begin() as c:
        apply_payload(c, {"kind": "products", "records": [{"id": 60, "name": "Producto", "product_type": "product"}]}, TODAY)
        apply_payload(c, {"kind": "variants", "records": [variant(600), variant(601), variant(603, total_on_hand=None)]}, OLD)
        c.execute(stock_snapshots.update().where(stock_snapshots.c.variant_id == 600).values(on_hand=0, available=0))   # an old zero
        apply_payload(c, {"kind": "variants", "records": [variant(600, is_infinite_stock=True, total_on_hand=0), variant(602)]}, TODAY)
    return engine


def test_stock_export_leaves_out_unlimited_and_never_measured_and_dates_older_figures(client, seeded):
    body = client.get("/export/stock", headers=auth()).json()
    jsonschema.validate(body, json.loads((DTO / "stock_export.v1.schema.json").read_text()), cls=jsonschema.Draft202012Validator)
    rows = {v["variant_id"]: v for v in body["variants"]}
    assert set(rows) == {601, 602}
    assert (rows[601]["on_hand"], rows[601]["as_of"]) == (3, OLD.isoformat())
    assert rows[602]["as_of"] == TODAY.isoformat()


def test_an_unlimited_variant_raises_no_risk_and_no_censoring(seeded):
    with seeded.begin() as c:
        assert 600 not in {r["variant_id"] for r in evaluate_risks(c, as_of=TODAY) if r["risk_type"] == "stockout"}   # a missing VAT rate is still a data risk
        rebuild(c)
        assert 600 not in set(c.execute(select(stock_history.c.variant_id)).scalars())


def test_the_sku_detail_says_unlimited_with_no_stock_or_coverage(client, seeded):
    body = client.get("/dashboard/skus/SYN-U600", headers=auth("buyer")).json()
    jsonschema.validate(body, json.loads((DTO / "dashboard_sku.v1.schema.json").read_text()), cls=jsonschema.Draft202012Validator)
    assert body["is_infinite_stock"] is True and body["stock"]["on_hand"] is None and body["coverage"] is None
    assert client.get("/dashboard/skus/SYN-U602", headers=auth("buyer")).json().get("is_infinite_stock", False) is False


def test_an_unlimited_variant_is_outside_every_dashboard_scope(seeded):
    from dashboard.kpis import Filters, variant_scope
    with seeded.connect() as c:
        assert 600 not in variant_scope(c, Filters())
    with seeded.begin() as c:                                   # even a stray snapshot written later is ignored
        c.execute(insert(stock_snapshots).values(variant_id=600, warehouse_id=ALL_WAREHOUSES, snapshot_date=TODAY + timedelta(days=1), on_hand=0, available=0, reserved=0))
        assert 600 not in {r["variant_id"] for r in evaluate_risks(c, as_of=TODAY + timedelta(days=1)) if r["risk_type"] == "stockout"}


def test_the_product_detail_says_unlimited_and_shows_no_stock(client, seeded):
    body = client.get("/skus/SYN-U600", headers=auth()).json()
    assert body["variant"]["is_infinite_stock"] is True and body["stock"] is None

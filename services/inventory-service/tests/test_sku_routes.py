"""Feature 014 (T090, FR-008a): inventory-service answers by SKU for the gateway; the machine route by `variant_id` stays; every row a person can see carries the SKU."""

import json
from pathlib import Path

import jsonschema
import pytest
from conftest import auth
from db.tables import variants
from reference_dataset import freeze_clock, seed_reference
from sqlalchemy import insert
from test_review_and_metrics import T, add


@pytest.fixture
def seeded(engine, monkeypatch):
    freeze_clock(monkeypatch)
    seed_reference(engine)
    return engine


def test_the_sku_resolves_to_the_internal_id_for_the_gateway(client, seeded):
    res = client.get("/skus/SYN-001/variant", headers=auth("viewer"))
    assert res.status_code == 200
    body = res.json()
    assert body["sku"] == "SYN-001" and isinstance(body["id"], int) and body["name"]


def test_an_unknown_sku_is_not_found(client, seeded):
    res = client.get("/skus/NOPE-1/variant", headers=auth("viewer"))
    assert res.status_code == 404 and res.json()["detail"] == "sku_not_found"
    assert client.get("/skus/NOPE-1", headers=auth("viewer")).status_code == 404


def test_the_product_detail_by_sku_equals_the_one_by_internal_id(client, seeded):
    vid = client.get("/skus/SYN-001/variant", headers=auth("viewer")).json()["id"]
    by_sku = client.get("/skus/SYN-001", headers=auth("viewer"))
    by_id = client.get(f"/variants/{vid}", headers=auth("viewer"))
    assert by_sku.status_code == 200
    page, machine = by_sku.json(), by_id.json()
    assert page["variant"]["origin"] == "erp"                    # feature 023: a product of a local file says so
    assert machine["variant"]["id"] == vid                              # the machine route stays as it was
    assert "id" not in page["variant"] and "id" not in page["variant"]["product"]       # the browser's page has no internal id
    assert {**page, "variant": None} == {**machine, "variant": None} and page["variant"]["sku"] == "SYN-001"


def test_every_risk_row_carries_the_sku(client, seeded):
    rows = client.get("/risk", headers=auth("viewer")).json()
    assert rows and all(isinstance(r.get("sku"), str) and r["sku"] for r in rows)


REVIEW_SCHEMA = json.loads((Path(__file__).resolve().parents[3] / "packages" / "contracts" / "dto" / "data_quality_review.v1.schema.json").read_text())


def test_review_items_name_the_product_by_its_exact_sku_or_null(client, engine):
    """MMI-13 (spec 019): a known variant returns its SKU; a NULL, blank or missing catalogue SKU returns null and the item stays listed."""
    with engine.begin() as c:
        c.execute(insert(variants).values(external_id=1, sku="SYN-1", name="Variante"))
        c.execute(insert(variants).values(external_id=2, sku=None, name="Sin SKU"))
        c.execute(insert(variants).values(external_id=3, sku="   ", name="SKU en blanco"))
        c.execute(insert(variants).values(external_id=9000001, sku="SYN-9000001", name="Carga local"))
    for movement, variant in ((11, 1), (12, 2), (13, 3), (14, 4), (15, 9000001)):   # variant 4 is not in the catalogue
        add(engine, movement, "sale_shipment", -1, T(3), quarantined=True, codes="unreferenced_sale", variant=variant)

    body = client.get("/review", headers=auth("buyer")).json()
    assert body["count"] == len(body["items"]) == 5
    assert {i["id"]: i["sku"] for i in body["items"]} == {11: "SYN-1", 12: None, 13: None, 14: None, 15: "SYN-9000001"}
    assert list(jsonschema.Draft202012Validator(REVIEW_SCHEMA).iter_errors(body)) == []

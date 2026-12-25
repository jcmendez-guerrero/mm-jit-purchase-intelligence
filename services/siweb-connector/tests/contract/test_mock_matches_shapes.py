"""Feature 022 (T020): every answer of the simulated ERP satisfies the documented shapes, so tests exercise the real contract."""

import pytest
from contract.shapes import BASE, problems
from fastapi.testclient import TestClient
from generator.dataset import GenerationConfig, generate
from siweb_mock.app import create_app
from siweb_mock.state import TOKEN


@pytest.fixture(scope="module")
def client():
    data = generate(GenerationConfig(n_variants=60, months=2))
    http = TestClient(create_app(data), base_url="http://mock.test")
    http.headers["Authorization"] = f"Bearer {TOKEN}"
    return http, data


def rows(http, path, **params):
    r = http.get(BASE + path, params={"limit": 100, **params})
    assert r.status_code == 200, path
    return r.json()["data"]


def bad(kind, records):
    return {i: p for i, rec in enumerate(records) if (p := problems(kind, rec))}


def test_lists_match_the_shapes(client):
    http, _ = client
    for kind, path in [("warehouses", "/warehouses"), ("products", "/products"), ("variants", "/variants"), ("movements", "/movements")]:
        got = rows(http, path)
        assert got and not bad(kind, got), (kind, bad(kind, got))


def test_variant_detail_and_supplier_lists_match_the_shapes(client):
    http, data = client
    details = [http.get(f"{BASE}/variants/{v['id']}").json()["data"] for v in data.variants]
    assert not bad("lots", details), bad("lots", details)
    suppliers = [row for p in data.products for row in rows(http, f"/products/{p['id']}/suppliers")]
    assert suppliers and not bad("supplier_costs", suppliers), bad("supplier_costs", suppliers)


def test_the_dataset_covers_the_cases_the_stories_need(client):
    http, data = client
    details = {v["id"]: http.get(f"{BASE}/variants/{v['id']}").json()["data"] for v in data.variants}
    products = {p["id"]: p for p in rows(http, "/products")}
    assert any(p["product_type"] == "service" for p in products.values())
    assert any(d["is_infinite_stock"] for d in details.values())
    levels = [lv for d in details.values() for lv in d["stock_levels"]]
    assert any(lv["batch_number"] is None and lv["expiry_date"] is None for lv in levels)
    assert any(len({lv["warehouse_id"] for lv in d["stock_levels"]}) >= 2 and len(d["stock_levels"]) >= 3 for d in details.values())
    by_code = {}
    for lv in levels:
        if lv["batch_number"]:
            by_code.setdefault(lv["batch_number"], set()).add(lv["expiry_date"])
    assert any(len(dates) >= 2 for dates in by_code.values())
    assert any(isinstance(m["reference_id"], str) and not m["reference_id"].isdigit() for m in rows(http, "/movements", limit=100) if m.get("reference_id"))
    assert any(p.get("brand") for p in products.values()) and any(p.get("category") for p in products.values())
    assert any(lv.get("allocated") is not None for lv in levels)

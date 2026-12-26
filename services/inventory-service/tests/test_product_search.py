"""Feature 023 (T081): products by SKU or part of the name. Synthetic catalogue; no internal id is returned."""

import json

import pytest
from conftest import auth
from contract_schema import check
from db.tables import products, variants
from demand.provenance import SURROGATE_BASE
from sqlalchemy import insert

ROWS = [
    (1, "CAN-1", "Champú Ñandú"), (2, "CAN-10", "Pienso canino"), (3, "XCAN-1", "Arnés"), (4, "AAA-1", "Correa can-1 roja"), (5, None, "Champú sin código"),
    (6, "  ", "Champú en blanco"), (8, "SIN-NOMBRE", None), (SURROGATE_BASE + 1, "CAN-1L", "Champú local")]


@pytest.fixture
def seeded(engine):
    with engine.begin() as c:
        c.execute(insert(products).values(external_id=1, name="P", status="active", missed_syncs=0))
        c.execute(insert(variants), [{"external_id": i, "product_id": 1, "sku": s, "name": n, "is_service": False} for i, s, n in ROWS])
        c.execute(insert(variants).values(external_id=7, product_id=1, sku="CAN-SERV", name="Champú servicio", is_service=True))
    return engine


def search(client, q):
    r = client.get("/products/search", params={"q": q}, headers=auth())
    assert r.status_code == 200
    check("product_search.v1", r.json())
    return r.json()


def test_the_exact_sku_comes_first_then_the_prefix_then_the_rest_and_local_products_last(client, seeded):
    out = search(client, " can-1 ")
    assert [p["sku"] for p in out["products"]] == ["CAN-1", "CAN-10", "AAA-1", "XCAN-1", "CAN-1L"] and out["total"] == 5
    assert [p["origin"] for p in out["products"]] == ["erp"] * 4 + ["local_export"]


def test_case_and_accents_are_ignored_and_services_and_products_without_sku_are_left_out(client, seeded):
    assert [p["sku"] for p in search(client, "CHAMPU")["products"]] == ["CAN-1", "CAN-1L"]
    assert [p["sku"] for p in search(client, "ñandu")["products"]] == ["CAN-1"]
    assert search(client, "sin-n")["products"] == [{"sku": "SIN-NOMBRE", "name": None, "origin": "erp"}]
    assert search(client, "zzz") == {"total": 0, "products": []}


def test_at_most_twenty_are_listed_and_all_are_counted_without_internal_ids(client, seeded):
    with seeded.begin() as c:
        c.execute(insert(variants), [{"external_id": 70_000 + i, "product_id": 1, "sku": f"LOTE-{i:02d}", "name": "Muchos"} for i in range(35)])
    out = search(client, "muchos")
    assert out["total"] == 35 and [p["sku"] for p in out["products"]] == [f"LOTE-{i:02d}" for i in range(20)]
    assert "id" not in out["products"][0] and "700" not in json.dumps(out)


@pytest.mark.parametrize("q", ["", "ab", "  ab  ", "x" * 61, "x" * 500, "abc\n1"])
def test_a_text_that_is_too_short_too_long_or_not_printable_is_refused(client, seeded, q):
    r = client.get("/products/search", params={"q": q}, headers=auth())
    assert (r.status_code, r.json()["detail"]) == (422, "request_invalid")


def test_the_text_and_a_session_are_needed(client, seeded):
    assert client.get("/products/search", headers=auth()).status_code == 422
    assert client.get("/products/search?q=can").status_code == 401


def test_every_result_opens_its_product_page_and_says_where_it_comes_from(client, seeded):
    """T099, T105: what the page cannot open is not offered; a product that is also in a local file is the ERP one."""
    with seeded.begin() as c:
        c.execute(insert(variants), [{"external_id": i, "product_id": 1, "sku": s, "name": "Oferta"} for i, s in
                                     [(20, "DOBLE"), (21, "DOBLE"), (22, "CON ESPACIO"), (23, "AMBOS"), (SURROGATE_BASE + 23, "AMBOS"), (SURROGATE_BASE + 24, "SOLO-LOCAL")]])
    out = search(client, "oferta")
    assert [(p["sku"], p["origin"]) for p in out["products"]] == [("AMBOS", "erp"), ("SOLO-LOCAL", "local_export")] and out["total"] == 2
    for p in out["products"]:
        page = client.get(f"/dashboard/skus/{p['sku']}", headers=auth())
        assert page.status_code == 200 and page.json()["origin"] == p["origin"]
    assert client.get("/dashboard/skus/DOBLE", headers=auth()).status_code == 404

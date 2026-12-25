"""T018 (feature 022): creating special orders through the service API."""

from conftest import add_product
from db.tables import audit_events, special_order_lines, special_orders
from proposal_support import h
from sqlalchemy import func, select


def test_the_same_idempotency_key_returns_the_same_order(api, engine):
    c, _ = api
    with engine.begin() as conn:
        add_product(conn, 1, 10, sku="SYN-1")
    body = {"lines": [{"sku": "SYN-1", "qty": 1}]}
    a = c.post("/special-orders", json=body, headers=h("shop", **{"Idempotency-Key": "k-1"}))
    b = c.post("/special-orders", json=body, headers=h("shop", **{"Idempotency-Key": "k-1"}))
    assert a.status_code == b.status_code == 201 and a.json()["id"] == b.json()["id"]
    with engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(special_orders)).scalar() == 1


def test_invalid_lines_are_refused(api, engine):
    c, _ = api
    with engine.begin() as conn:
        add_product(conn, 1, 10, sku="SYN-1")
    for line in ({"sku": "SYN-1", "description": "Pienso", "qty": 1}, {"qty": 1}, {"description": "   ", "qty": 1}, {"sku": "NO-EXISTE", "qty": 1}):
        r = c.post("/special-orders", json={"lines": [line]}, headers=h("shop"))
        assert r.status_code == 422 and r.json()["detail"] == "special_order_invalid_line", line
    for line in ({"sku": "SYN-1", "qty": 0}, {"description": "x" * 121, "qty": 1}):
        assert c.post("/special-orders", json={"lines": [line]}, headers=h("shop")).status_code == 422


def test_an_uncatalogued_line_waits_for_a_sku_and_is_not_logged(api, engine):
    c, _ = api
    r = c.post("/special-orders", json={"lines": [{"description": "Champu sintetico 250 ml", "qty": 2}]}, headers=h("shop"))
    assert r.status_code == 201
    ln = r.json()["lines"][0]
    assert (ln["state"], ln["sku"], ln["description"]) == ("pending_link", None, "Champu sintetico 250 ml")
    with engine.connect() as conn:
        assert conn.execute(select(special_order_lines.c.variant_id)).scalar() is None
        audit = " ".join(str(r.after) for r in conn.execute(select(audit_events)).all())
    assert "Champu" not in audit                                         # the description never reaches the audit


def test_viewers_and_approvers_cannot_register(api):
    c, _ = api
    for role in ("viewer", "approver"):
        r = c.post("/special-orders", json={"lines": [{"description": "x", "qty": 1}]}, headers=h(role))
        assert r.status_code == 403 and r.json()["detail"] == "auth_forbidden_role"


class StockSource:
    def fetch(self):
        return {"snapshot_date": "2026-11-09", "variants": [{"variant_id": 1, "product_id": 10, "on_hand": 5, "available": 4}]}


def test_the_create_response_shows_available_stock_and_its_date(api, engine):
    c, _ = api
    with engine.begin() as conn:
        add_product(conn, 1, 10, sku="SYN-1")
    c.app.state.inputs_provider.stock = StockSource()
    r = c.post("/special-orders", json={"lines": [{"sku": "SYN-1", "qty": 1}]}, headers=h("shop"))
    assert r.json()["lines"][0]["stock"] == {"available": 4, "as_of": "2026-11-09"}
    assert "variant_id" not in str(r.json())


def test_products_are_found_by_sku_or_name_without_siweb_ids(api, engine):
    c, _ = api
    with engine.begin() as conn:
        add_product(conn, 1, 10, sku="SYN-1")
    r = c.get("/special-orders/products", params={"q": "syn"}, headers=h("shop"))
    assert r.status_code == 200 and [p["sku"] for p in r.json()["products"]] == ["SYN-1"] and "variant_id" not in r.text
    assert c.get("/special-orders/products", params={"q": "s"}, headers=h("shop")).status_code == 422

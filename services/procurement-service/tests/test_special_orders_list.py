"""T034 (feature 022, FR-020, FR-024): the "Pedidos" list."""

from datetime import date, timedelta

from builders import add_special_order
from conftest import NOW, add_product
from proposal_support import h


def test_filters_search_and_flags(api, engine):
    c, _ = api
    with engine.begin() as conn:
        add_product(conn, 1, 10, sku="SYN-1")
        add_product(conn, 2, 20, sku="SYN-2")
        late, _ = add_special_order(conn, [(1, 1, "pending")], date_needed=date(2020, 1, 1), customer=(501, "Ana Sintetica"))
        waiting, _ = add_special_order(conn, [(2, 1, "received")], now=NOW - timedelta(days=3))
        closed, _ = add_special_order(conn, [(2, 1, "handed_over")], customer=(502, "Bea Sintetica"))
    from db.tables import special_orders
    from sqlalchemy import update

    with engine.begin() as conn:
        conn.execute(update(special_orders).where(special_orders.c.id == closed).values(customer_state="blocked", closed_at=NOW))
    every = c.get("/special-orders", headers=h("shop")).json()
    assert every["total"] == 3
    by_id = {o["id"]: o for o in every["orders"]}
    assert by_id[late]["overdue"] is True and by_id[late]["customer_name"] == "Ana Sintetica"
    assert by_id[waiting]["waiting_for_collection"] is True and by_id[waiting]["days_waiting"] >= 3
    assert by_id[closed]["customer_name"] is None
    assert [o["id"] for o in c.get("/special-orders", params={"state": "received"}, headers=h("shop")).json()["orders"]] == [waiting]
    assert [o["id"] for o in c.get("/special-orders", params={"q": "syn-1"}, headers=h("shop")).json()["orders"]] == [late]
    assert [o["id"] for o in c.get("/special-orders", params={"q": "ana"}, headers=h("shop")).json()["orders"]] == [late]
    assert c.get("/special-orders", params={"q": "bea"}, headers=h("shop")).json()["orders"] == []   # a blocked customer is not searchable
    assert c.get("/special-orders", headers=h("viewer")).status_code == 403

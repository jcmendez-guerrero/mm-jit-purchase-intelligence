"""T044 (feature 022, FR-018, FR-019): blocking, erasure, the audited admin view and deletion after 5 years."""

from datetime import timedelta

from builders import add_special_order
from conftest import NOW
from db.tables import audit_events, special_orders
from proposal_support import h
from special_orders.retention import delete_expired
from sqlalchemy import select, update


def _close(engine, oid, when):
    with engine.begin() as conn:
        conn.execute(update(special_orders).where(special_orders.c.id == oid).values(closed_at=when, customer_state="blocked", blocked_at=when))


def test_erasure_blocks_every_order_of_the_customer(api, engine):
    c, _ = api
    with engine.begin() as conn:
        a, _ = add_special_order(conn, [(1, 1, "pending")], customer=(501, "Ana Sintetica"))
        b, _ = add_special_order(conn, [(1, 1, "pending")], customer=(501, "Ana Sintetica"))
        other, _ = add_special_order(conn, [(1, 1, "pending")], customer=(502, "Bruno Ficticio"))
    assert c.post("/admin/customers/501/erasure", headers=h("shop")).status_code == 403
    assert c.post("/admin/customers/501/erasure", headers=h("admin")).json() == {"blocked_orders": 2}
    names = {o["id"]: o["customer_name"] for o in c.get("/special-orders", headers=h("shop")).json()["orders"]}
    assert names == {a: None, b: None, other: "Bruno Ficticio"}
    assert c.get("/special-orders", params={"q": "ana"}, headers=h("shop")).json()["orders"] == []


def test_the_admin_view_needs_a_reason_and_is_audited(api, engine):
    c, _ = api
    with engine.begin() as conn:
        oid, _ = add_special_order(conn, [(1, 1, "handed_over")], customer=(501, "Ana Sintetica"))
    _close(engine, oid, NOW)
    assert c.post(f"/admin/special-orders/{oid}/customer", json={"reason": "curiosidad"}, headers=h("admin")).status_code == 422
    assert c.post(f"/admin/special-orders/{oid}/customer", json={"reason": "legal_claim"}, headers=h("buyer")).status_code == 403
    r = c.post(f"/admin/special-orders/{oid}/customer", json={"reason": "legal_claim"}, headers=h("admin"))
    assert r.json() == {"customer_ref": 501, "customer_name": "Ana Sintetica"}
    with engine.connect() as conn:
        row = conn.execute(select(audit_events).where(audit_events.c.action == "special_order.customer_viewed")).first()
    assert row.actor == "user-admin" and row.after == {"customer_ref": 501, "reason": "legal_claim"}


def test_customer_data_is_deleted_five_years_after_closing_and_not_before(engine):
    with engine.begin() as conn:
        old, _ = add_special_order(conn, [(1, 1, "handed_over")], customer=(501, "Ana Sintetica"))
        young, _ = add_special_order(conn, [(1, 1, "handed_over")], customer=(502, "Bruno Ficticio"))
    _close(engine, old, NOW - timedelta(days=5 * 365 + 2))
    _close(engine, young, NOW - timedelta(days=5 * 365 - 2))
    with engine.begin() as conn:
        assert delete_expired(conn, NOW) == 1
        rows = {r.id: (r.customer_ref, r.customer_name, r.customer_state) for r in conn.execute(select(special_orders)).all()}
    assert rows[old] == (None, None, "deleted") and rows[young] == (502, "Bruno Ficticio", "blocked")

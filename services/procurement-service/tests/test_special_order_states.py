"""T032 (feature 022): line state rules, cancellation and closing."""

from builders import add_special_order
from conftest import add_product
from db.tables import audit_events, special_order_lines, special_orders
from proposal_support import generate, h
from sqlalchemy import select
from test_special_order_draft import _line, _setup


def _order(engine, oid):
    with engine.connect() as c:
        return c.execute(select(special_orders).where(special_orders.c.id == oid)).first()


def _states(engine, oid):
    with engine.connect() as c:
        return c.execute(select(special_order_lines.c.state).where(special_order_lines.c.order_id == oid).order_by(special_order_lines.c.id)).scalars().all()


def test_ordered_lines_are_locked_and_cancelling_them_needs_confirmation(api, engine):
    c, _ = api
    with engine.begin() as conn:
        add_product(conn, 1, 10, sku="SYN-1")
        oid, (lid,) = add_special_order(conn, [(1, 2, "ordered")])
    r = c.patch(f"/special-orders/{oid}", json={"version": 1, "quantities": {lid: 3}}, headers=h("shop"))
    assert r.status_code == 409 and r.json()["detail"] == "special_order_line_locked"
    r = c.post(f"/special-orders/{oid}/cancel", json={"version": 1}, headers=h("shop"))
    assert r.status_code == 409 and r.json()["detail"] == "special_order_already_ordered"
    r = c.post(f"/special-orders/{oid}/cancel", json={"version": 1, "confirm": True}, headers=h("shop"))
    assert r.status_code == 200 and r.json()["lines"][0]["state"] == "cancelled" and r.json()["closed_at"]


def test_cancelling_a_draft_line_takes_its_units_out_of_the_draft(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    order = c.post("/special-orders", json={"lines": [{"sku": "SYN-2", "qty": 3}]}, headers=h("shop")).json()
    assert _line(engine, pid, 2).special_order_qty == 3
    c.post(f"/special-orders/{order['id']}/cancel", json={"version": 1}, headers=h("shop"))
    assert _line(engine, pid, 2).special_order_qty == 0


def test_handing_over_the_last_line_closes_the_order_and_blocks_its_customer(api, engine):
    c, _ = api
    with engine.begin() as conn:
        oid, (l1, l2) = add_special_order(conn, [(1, 1, "received"), (2, 1, "received")], customer=(501, "Cliente Sintetico"))
    assert c.post(f"/special-orders/{oid}/lines/{l1}/handed-over", headers=h("shop")).json()["closed_at"] is None
    assert c.post(f"/special-orders/{oid}/lines/{l1}/handed-over", headers=h("shop")).json()["detail"] == "special_order_line_locked"
    out = c.post(f"/special-orders/{oid}/lines/{l2}/handed-over", headers=h("shop")).json()
    assert out["closed_at"] and out["customer_state"] == "blocked" and out["customer_name"] is None
    o = _order(engine, oid)
    assert o.blocked_at is not None and o.customer_ref == 501           # kept for the retention period, hidden from daily use
    with engine.connect() as conn:
        assert "Cliente" not in " ".join(str(r.after) + str(r.before) for r in conn.execute(select(audit_events)).all())


def test_linking_a_sku_is_for_buyers_and_clears_the_short_name(api, engine):
    c, _ = api
    with engine.begin() as conn:
        add_product(conn, 1, 10, sku="SYN-1")
        oid, (lid,) = add_special_order(conn, [(None, 1, "pending_link", "Champu sintetico")])
    assert c.post(f"/special-orders/{oid}/lines/{lid}/link", json={"sku": "SYN-1"}, headers=h("shop")).status_code == 403
    out = c.post(f"/special-orders/{oid}/lines/{lid}/link", json={"sku": "SYN-1"}, headers=h("buyer")).json()
    assert (out["lines"][0]["sku"], out["lines"][0]["description"], out["lines"][0]["state"]) == ("SYN-1", None, "pending")
    assert _states(engine, oid) == ["pending"]

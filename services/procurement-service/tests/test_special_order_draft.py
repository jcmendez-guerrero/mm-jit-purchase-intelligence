"""T017 (feature 022, research R4): a registered order changes the current draft; editors can never approve (FR-006, FR-008, FR-009)."""

from decimal import Decimal

from conftest import add_product
from costs.rules import CostRules
from costs.store import NewCost, add_version
from db.tables import proposal_lines, proposals, special_order_allocations, special_order_lines
from proposal_support import approve_flow, generate, h
from sqlalchemy import select


def _setup(engine, sid):
    with engine.begin() as c:
        add_product(c, 1, 10, sku="SYN-1")
        add_product(c, 2, 20, sku="SYN-2")
        add_version(c, NewCost(product_id=20, supplier_id=sid, cost_with_recargo=Decimal("2.50"), source="siweb_product_supplier", actor="siweb-import", pack_size=4),
                    CostRules())


def _line(engine, pid, vid):
    with engine.connect() as c:
        return c.execute(select(proposal_lines).where(proposal_lines.c.proposal_id == pid, proposal_lines.c.variant_id == vid)).first()


def _order(c, *lines, role="shop", key=None):
    headers = h(role, **({"Idempotency-Key": key} if key else {}))
    r = c.post("/special-orders", json={"lines": [{"sku": s, "qty": q} for s, q in lines]}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def test_registering_raises_an_existing_line_and_bumps_the_version(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    before = _line(engine, pid, 1)
    order = _order(c, ("SYN-1", 2))
    after = _line(engine, pid, 1)
    assert before.explanation["need"] == 10 and before.qty == 12
    assert after.qty == 12 and after.special_order_qty == 2           # 10 + 2 fill the same two packs of 6: rounded once, not twice
    assert after.explanation["special_orders"] == [{"order_id": order["id"], "qty": 2, "registered_at": after.explanation["special_orders"][0]["registered_at"]}]
    p = c.get(f"/proposals/{pid}", headers=h("viewer")).json()
    assert p["version"] == 2 and p["last_edited_by"] == "user-shop"
    assert order["lines"][0]["state"] == "in_proposal"


def test_registering_adds_a_missing_line_with_pack_rounding_and_group_totals(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    _order(c, ("SYN-2", 3))
    ln = _line(engine, pid, 2)
    assert (ln.qty, ln.special_order_qty, ln.supplier_id, Decimal(str(ln.line_total))) == (4, 3, sid, Decimal("10.00"))
    group = next(g for g in c.get(f"/proposals/{pid}", headers=h("viewer")).json()["supplier_groups"] if g["supplier_id"] == sid)
    assert Decimal(group["subtotal"]) == sum(Decimal(str(x.line_total)) for x in [_line(engine, pid, 1), ln])


def test_a_submitted_or_approved_proposal_is_never_changed(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    approve_flow(c, pid)
    before = _line(engine, pid, 1)
    order = _order(c, ("SYN-1", 1))
    assert _line(engine, pid, 1).qty == before.qty and order["lines"][0]["state"] == "pending"     # the next generation includes it


def test_the_registering_user_and_every_earlier_editor_cannot_approve(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    line = c.get(f"/proposals/{pid}", headers=h("viewer")).json()["lines"][0]
    assert c.patch(f"/proposals/{pid}/lines/{line['id']}", json={"qty": line["qty"] + 6}, headers=h("buyerapprover", **{"If-Match": "1"})).status_code == 200
    _order(c, ("SYN-1", 1), role="admin")                       # a later edit replaces the last editor...
    with engine.connect() as conn:
        p = conn.execute(select(proposals).where(proposals.c.id == pid)).first()
    assert p.last_edited_by == "user-admin" and set(p.edited_by) == {"user-buyerapprover", "user-admin"}
    assert c.post(f"/proposals/{pid}/submit", headers=h("buyer")).status_code == 200
    r = c.post(f"/proposals/{pid}/approve", headers=h("buyerapprover"))      # ...but never clears the earlier one
    assert r.status_code == 403 and r.json()["detail"] == "separation_of_duties"
    assert c.post(f"/proposals/{pid}/approve", headers=h("admin")).json()["detail"] == "separation_of_duties"


def test_editing_the_quantity_moves_the_draft_by_the_difference(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    order = _order(c, ("SYN-2", 3))
    r = c.patch(f"/special-orders/{order['id']}", json={"version": 1, "quantities": {order["lines"][0]["id"]: 5}}, headers=h("shop"))
    assert r.status_code == 200 and r.json()["version"] == 2
    ln = _line(engine, pid, 2)
    assert (ln.qty, ln.special_order_qty) == (8, 5)
    with engine.connect() as conn:
        assert conn.execute(select(special_order_allocations.c.qty)).scalars().all() == [5]
        assert conn.execute(select(special_order_lines.c.state)).scalars().all() == ["in_proposal"]
    stale = c.patch(f"/special-orders/{order['id']}", json={"version": 1, "quantities": {}}, headers=h("shop"))
    assert stale.status_code == 409 and stale.json()["detail"] == "special_order_conflict"

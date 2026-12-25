"""Phase 8 of feature 022: every special unit is bought once across weeks, returned drafts and cancellations, and each step is audited."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from approvals.workflow import decide
from builders import add_special_order, inputs, offer, terms, variant
from conftest import NOW, add_product
from db.tables import (
    audit_events,
    product_refs,
    proposals,
    special_order_allocations,
    special_order_lines,
    special_orders,
)
from mmi_common.auth import Principal
from orders.confirm import ConfirmLine, confirm_order
from proposal_support import Blob, approve_flow, generate, h
from proposals.generate import generate as solve
from proposals.generate import store
from special_orders import held_qty, incoming_special, open_special_qty
from special_orders.states import attention
from sqlalchemy import select, update
from test_special_order_draft import _line, _order, _setup


def _version(c, pid):
    return c.get(f"/proposals/{pid}", headers=h("viewer")).json()["version"]


def _get(c, oid):
    return c.get(f"/special-orders/{oid}", headers=h("shop")).json()


def _state(c, oid):
    return _get(c, oid)["lines"][0]["state"]


def _patch_qty(c, order, qty):
    r = c.patch(f"/special-orders/{order['id']}", json={"version": _get(c, order["id"])["version"], "quantities": {order["lines"][0]["id"]: qty}}, headers=h("shop"))
    assert r.status_code == 200, r.text


def _cancel(c, oid, **body):
    r = c.post(f"/special-orders/{oid}/cancel", json={"version": _get(c, oid)["version"], **body}, headers=h("shop"))
    assert r.status_code == 200, r.text


def _reject(engine, pid):
    with engine.begin() as conn:
        v = conn.execute(select(proposals.c.version).where(proposals.c.id == pid)).scalar_one()
        decide(conn, pid, Principal("user-approver", frozenset({"viewer", "approver"}), datetime.now(UTC)), v, approve=False)


def _store(conn, sid, week, special, on_hand=0, now=NOW):
    return store(conn, solve(inputs([replace(variant(1, [offer(sid, "1.00")], on_hand=on_hand), special_qty=special)], [terms(sid)])), "buyer-1", week, now=now)


# --- T069: no unit twice ---

def test_units_in_an_approved_proposal_are_not_proposed_again(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    order = _order(c, ("SYN-1", 5))
    with engine.connect() as conn:
        assert open_special_qty(conn) == {1: 5}                          # still a draft: a new proposal replaces it
    approve_flow(c, pid)
    with engine.connect() as conn:
        assert open_special_qty(conn) == {}
    with engine.begin() as conn:
        newer = _store(conn, sid, "2027-W30", 0)
    _patch_qty(c, order, 7)                                              # 5 are on their way in the approved one: only 2 more
    assert _line(engine, newer, 1).special_order_qty == 2 and _line(engine, pid, 1).special_order_qty == 5


def test_a_submitted_proposal_replaced_in_the_same_week_gives_its_units_back(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    _order(c, ("SYN-1", 5))
    assert c.post(f"/proposals/{pid}/submit", headers=h("buyer")).status_code == 200
    with engine.connect() as conn:
        week = conn.execute(select(proposals.c.week).where(proposals.c.id == pid)).scalar_one()
        assert open_special_qty(conn) == {} and open_special_qty(conn, week) == {1: 5}


def test_a_new_proposal_takes_the_units_out_of_the_older_draft(conn, engine):
    from conftest import add_supplier

    sid = add_supplier(conn)
    add_product(conn, 1, 10, sku="SYN-1")
    _oid, (lid,) = add_special_order(conn, [(1, 5, "pending")])
    old = _store(conn, sid, "2026-W45", 5, on_hand=10_000)
    new = _store(conn, sid, "2026-W46", 5, on_hand=10_000)
    held = {(a.proposal_id, a.qty) for a in conn.execute(select(special_order_allocations)).all()}
    assert held == {(new, 5)} and held_qty(conn) == {lid: 5} and old != new


# --- T070: rounded once, from the need ---

def test_line_quantities_follow_the_need_through_changes_and_cancellation(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    first = _order(c, ("SYN-1", 1))
    assert _line(engine, pid, 1).qty == 12                               # need 10 in packs of 6, plus 1
    second = _order(c, ("SYN-1", 2))
    assert _line(engine, pid, 1).qty == 18                               # 13
    _patch_qty(c, second, 1)
    assert _line(engine, pid, 1).qty == 12
    for o in (first, second):
        _cancel(c, o["id"])
    ln = _line(engine, pid, 1)
    assert (ln.qty, ln.special_order_qty, ln.explanation["need"]) == (12, 0, 10)


def test_cancelling_the_only_order_behind_a_line_leaves_nothing(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    o = _order(c, ("SYN-2", 1))
    assert _line(engine, pid, 2).qty == 4
    _cancel(c, o["id"])
    assert _line(engine, pid, 2).qty == 0


def test_a_buyers_quantity_is_the_base_after_a_manual_edit(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    ln = _line(engine, pid, 1)
    assert c.patch(f"/proposals/{pid}/lines/{ln.id}", json={"qty": 30}, headers=h("buyer", **{"If-Match": str(_version(c, pid))})).status_code == 200
    o = _order(c, ("SYN-1", 3))
    assert _line(engine, pid, 1).qty == 36
    _cancel(c, o["id"])
    assert _line(engine, pid, 1).qty == 30


# --- T072: a proposal that returns to draft ---

def test_a_rejected_proposal_takes_in_what_changed_since_it_was_submitted(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    gone = _order(c, ("SYN-2", 3))
    assert c.post(f"/proposals/{pid}/submit", headers=h("buyer")).status_code == 200
    late = _order(c, ("SYN-1", 4), role="buyerapprover")
    _cancel(c, gone["id"])
    assert _state(c, late["id"]) == "pending" and _line(engine, pid, 2).special_order_qty == 3
    _reject(engine, pid)
    assert _state(c, late["id"]) == "in_proposal" and _line(engine, pid, 1).special_order_qty == 4 and _line(engine, pid, 2).qty == 0
    assert c.post(f"/proposals/{pid}/submit", headers=h("buyer")).status_code == 200
    assert c.post(f"/proposals/{pid}/approve", headers=h("buyerapprover")).json()["detail"] == "separation_of_duties"
    assert c.post(f"/proposals/{pid}/approve", headers=h("approver")).status_code == 200      # rejecting made nobody an editor


def test_an_edit_after_submission_also_brings_orders_in(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    assert c.post(f"/proposals/{pid}/submit", headers=h("buyer")).status_code == 200
    order = _order(c, ("SYN-2", 3))
    ln = _line(engine, pid, 1)
    r = c.patch(f"/proposals/{pid}/lines/{ln.id}", json={"qty": 18}, headers=h("buyer", **{"If-Match": str(_version(c, pid))}))
    assert r.status_code == 200 and _state(c, order["id"]) == "in_proposal" and _line(engine, pid, 2).special_order_qty == 3
    assert _line(engine, pid, 1).qty == 18


def test_a_replaced_draft_returns_its_orders_to_pending(conn):
    from conftest import add_supplier

    sid = add_supplier(conn)
    add_product(conn, 1, 10, sku="SYN-1")
    _oid, (lid,) = add_special_order(conn, [(1, 5, "pending")])
    _store(conn, sid, "2026-W45", 5)
    assert conn.execute(select(special_order_lines.c.state)).scalar_one() == "in_proposal"
    conn.execute(update(product_refs).where(product_refs.c.variant_id == 1).values(status="discontinued"))
    _store(conn, sid, "2026-W45", 0)                                     # replaces it and buys nothing for the order: the product is inactive now
    assert conn.execute(select(special_order_lines.c.state)).scalar_one() == "pending" and held_qty(conn).get(lid, 0) == 0


# --- T082, T083, T076: supplier order, receipt, attention ---

@pytest.fixture
def ordered(api, engine, tmp_path):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    order = _order(c, ("SYN-1", 5))
    approve_flow(c, pid)
    with engine.begin() as conn:
        confirm_order(conn, pid, sid, [ConfirmLine(1, 18, Decimal("1.00"))], "buyer-1", Blob(tmp_path))
    return c, order


def test_units_on_their_way_for_a_customer_are_not_incoming_stock(ordered, engine):
    c, order = ordered
    with engine.connect() as conn:
        assert incoming_special(conn) == {1: 5}
    assert c.post(f"/special-orders/{order['id']}/lines/{order['lines'][0]['id']}/received", json={"qty": 2}, headers=h("shop")).status_code == 200
    with engine.connect() as conn:
        assert incoming_special(conn) == {1: 3}
        got = [e.after for e in conn.execute(select(audit_events).where(audit_events.c.action == "special_order.received")).all()]
        moved = [e.after["state"] for e in conn.execute(select(audit_events).where(audit_events.c.action == "special_order.state_changed")).all()]
    assert got == [{"line_id": order["lines"][0]["id"], "received_qty": 2}] and moved == ["in_proposal", "ordered"]


def test_units_cancelled_after_ordering_are_listed_without_a_customer_for_a_month(ordered, engine):
    c, order = ordered
    _cancel(c, order["id"], confirm=True)
    (row,) = c.get("/special-orders/attention", headers=h("buyer")).json()["lines"]
    assert (row["reason"], row["qty"], row["sku"]) == ("no_customer", 5, "SYN-1")
    with engine.connect() as conn:
        assert incoming_special(conn) == {} and attention(conn, datetime.now(UTC) + timedelta(days=31)) == []


def test_a_line_cancelled_after_approval_never_takes_the_units_of_another_order(api, engine, tmp_path):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    first, second = _order(c, ("SYN-1", 4)), _order(c, ("SYN-1", 4))
    approve_flow(c, pid)
    _cancel(c, first["id"])
    with engine.begin() as conn:
        confirm_order(conn, pid, sid, [ConfirmLine(1, 6, Decimal("1.00"))], "buyer-1", Blob(tmp_path))
    assert _state(c, second["id"]) == "ordered" and _state(c, first["id"]) == "cancelled"
    (row,) = c.get("/special-orders/attention", headers=h("buyer")).json()["lines"]
    assert (row["order_id"], row["qty"]) == (first["id"], 2)


def test_changing_the_date_needed_is_audited(api, engine):
    c, _ = api
    with engine.begin() as conn:
        oid, _ = add_special_order(conn, [(None, 1, "pending_link", "x")])
    assert c.patch(f"/special-orders/{oid}", json={"version": 1, "date_needed": "2026-12-01"}, headers=h("shop")).status_code == 200
    with engine.connect() as conn:
        e = conn.execute(select(audit_events).where(audit_events.c.action == "special_order.edited")).one()
    assert (e.before["date_needed"], e.after["date_needed"], e.actor) == (None, "2026-12-01", "user-shop")


# --- T077, T078, T071, T084, T087 ---

def test_an_inactive_product_is_flagged_listed_and_not_proposed(api, engine):
    c, sid = api
    _setup(engine, sid)
    with engine.begin() as conn:
        oid, _ = add_special_order(conn, [(1, 2, "pending")])
        conn.execute(update(product_refs).where(product_refs.c.variant_id == 1).values(status="discontinued"))
        assert open_special_qty(conn) == {}
    assert _get(c, oid)["lines"][0]["flags"] == ["product_inactive"]
    assert [x["reason"] for x in c.get("/special-orders/attention", headers=h("buyer")).json()["lines"]] == ["product_inactive"]


class _Gone:
    def detail(self, ref):
        from special_orders import SpecialOrderError

        raise SpecialOrderError("unknown_customer", 404)


def test_a_customer_missing_in_siweb_marks_the_order_for_review(api, engine):
    c, _ = api
    with engine.begin() as conn:
        oid, _ = add_special_order(conn, [(None, 1, "pending_link", "x")], customer=(501, "Ana Sintetica"))
        other, _ = add_special_order(conn, [(None, 1, "pending_link", "x")], customer=(502, "Otra Sintetica"))
    assert c.get("/customers/status", headers=h("shop")).json() == {"enabled": False}
    c.app.state.contacts = _Gone()
    assert c.get("/customers/status", headers=h("shop")).json() == {"enabled": True}
    assert c.get("/customers/501", headers=h("shop")).status_code == 404
    out = _get(c, oid)
    assert out["customer_state"] == "needs_review" and "customer_review" in out["lines"][0]["flags"] and _get(c, other)["customer_state"] == "active"
    with engine.connect() as conn:
        assert "Ana" not in " ".join(str(e.after) for e in conn.execute(select(audit_events)).all())


def test_the_stock_of_a_product_is_available_before_saving(api, engine):
    c, sid = api
    _setup(engine, sid)
    r = c.get("/special-orders/products/stock", params={"sku": "SYN-1"}, headers=h("shop"))
    assert r.status_code == 200 and set(r.json()) == {"sku", "stock"}
    assert c.get("/special-orders/products/stock", params={"sku": "SYN-NO"}, headers=h("shop")).status_code in (404, 422)
    assert c.get("/special-orders/products/stock", params={"sku": "SYN-1"}, headers=h("viewer")).status_code == 403


def test_the_losing_request_of_a_double_click_gets_the_first_order(api, engine, monkeypatch):
    from special_orders import orders

    c, _ = api
    body = {"lines": [{"description": "Champu sintetico", "qty": 1}]}
    first = c.post("/special-orders", json=body, headers=h("shop", **{"Idempotency-Key": "k1"})).json()
    real, calls = orders._by_key, []

    def blind_once(conn, key, digest):                                           # the other request had not committed when this one looked
        calls.append(key)
        return None if len(calls) == 1 else real(conn, key, digest)

    monkeypatch.setattr(orders, "_by_key", blind_once)
    again = c.post("/special-orders", json=body, headers=h("shop", **{"Idempotency-Key": "k1"}))
    assert again.status_code == 201 and again.json()["id"] == first["id"] and len(calls) == 2
    with engine.connect() as conn:
        assert len(conn.execute(select(special_orders)).all()) == 1

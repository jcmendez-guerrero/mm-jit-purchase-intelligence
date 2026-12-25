"""T099, T101-T103 and T105 (feature 022): manual receipts, budget excess after an order, reused keys, closed orders and clearing the date."""

from datetime import timedelta
from decimal import Decimal

import pytest
from builders import add_special_order
from conftest import NOW
from db.tables import inbound_order_lines, inbound_orders, proposals, special_order_lines, special_orders
from orders.confirm import ConfirmLine, confirm_order, open_inbound
from orders.reconcile import MANUAL_MATCH_DAYS, Receipt, reconcile_receipts
from policies.service import save_budget_cap
from proposal_support import generate, h
from proposals.edit import edit_line
from special_orders import SpecialOrderError, customers
from special_orders.orders import NewLine, create_order, edit_order
from special_orders.states import cancel, hand_over, mark_received
from sqlalchemy import select, update
from test_orders import Blob
from test_special_order_draft import _line, _order, _setup
from test_special_order_receipts import _approved, _lines

D = Decimal


def _ordered(conn, tmp_path, qty=5):
    pid, sa, o1, o2 = _approved(conn, 2, 3)
    confirm_order(conn, pid, sa, [ConfirmLine(1, qty, D("1.00"))], "buyer-1", Blob(tmp_path), NOW)
    return o1, o2


def _incoming(conn):
    return sum(q for q, _ in open_inbound(conn, NOW.date()).get(1, []))


def test_units_received_by_hand_are_no_longer_expected_and_their_movement_gives_nothing_to_others(conn, tmp_path):
    o1, o2 = _ordered(conn, tmp_path)
    mark_received(conn, o1, _lines(conn, o1).id, 2, "shop-1", NOW)
    assert _incoming(conn) == 3
    assert conn.execute(select(inbound_orders.c.status)).scalar_one() == "partially_received"
    blob = Blob(tmp_path)
    res = reconcile_receipts(conn, [Receipt(100, 1, 2)], NOW, blob)              # the late movement of those two units
    assert (res.matched, res.excess, len(res.pairs)) == (1, [], 1)               # its lot cost is still recorded
    assert (_lines(conn, o2).received_qty, _incoming(conn)) == (0, 3)
    reconcile_receipts(conn, [Receipt(101, 1, 3)], NOW, blob)                    # the rest of the delivery
    assert (_lines(conn, o2).state, _incoming(conn)) == ("received", 0)
    assert conn.execute(select(inbound_orders.c.status)).scalar_one() == "received"


def test_one_movement_for_units_received_by_hand_and_others(conn, tmp_path):
    o1, o2 = _ordered(conn, tmp_path)
    mark_received(conn, o1, _lines(conn, o1).id, 2, "shop-1", NOW)
    reconcile_receipts(conn, [Receipt(100, 1, 4)], NOW)
    assert (_lines(conn, o2).received_qty, _incoming(conn)) == (2, 1)


def test_a_movement_after_everything_was_received_by_hand_is_matched(conn, tmp_path):
    o1, o2 = _ordered(conn, tmp_path)
    for o, qty in ((o1, 2), (o2, 3)):
        mark_received(conn, o, _lines(conn, o).id, qty, "shop-1", NOW)
    assert conn.execute(select(inbound_orders.c.status)).scalar_one() == "received"
    res = reconcile_receipts(conn, [Receipt(100, 1, 5)], NOW)
    assert (res.matched, res.unmatched, res.excess) == (1, [], [])
    assert conn.execute(select(inbound_order_lines.c.manual_qty)).scalar_one() == 0


def test_a_much_later_movement_is_new_goods(conn, tmp_path):
    o1, o2 = _ordered(conn, tmp_path)
    mark_received(conn, o1, _lines(conn, o1).id, 2, "shop-1", NOW)
    reconcile_receipts(conn, [Receipt(100, 1, 3)], NOW + timedelta(days=MANUAL_MATCH_DAYS + 1))
    assert (_lines(conn, o2).state, _incoming(conn)) == ("received", 0)


def _flags(engine, pid):
    with engine.connect() as c:
        return c.execute(select(proposals.c.flags).where(proposals.c.id == pid)).scalar_one()


def test_an_order_over_the_budget_shows_the_excess_and_loses_it_again(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    with engine.begin() as conn:
        conn.execute(update(proposals).where(proposals.c.id == pid).values(budget=D("20")))
    order = _order(c, ("SYN-1", 100))
    flags = _flags(engine, pid)
    assert D(flags["over_budget"]) > 0 and "special_orders_over_budget" in flags["notes"]
    detail = c.get(f"/proposals/{pid}", headers=h("buyer")).json()
    assert "over_budget" in str(detail["lines"])
    r = c.post(f"/special-orders/{order['id']}/cancel", json={"version": 1}, headers=h("shop"))
    assert r.status_code == 200, r.text
    flags = _flags(engine, pid)
    assert D(flags["over_budget"]) == 0 and "special_orders_over_budget" not in flags["notes"]


def test_an_order_over_a_supplier_cap_names_the_supplier_until_the_line_is_lowered(api, engine):
    c, sid = api
    _setup(engine, sid)
    with engine.begin() as conn:
        save_budget_cap(conn, "week", "supplier", sid, D("60"), "admin-1")
    pid = generate(c)
    note = f"budget_bound:supplier:{sid}"
    assert note not in _flags(engine, pid)["notes"]
    _order(c, ("SYN-1", 100))
    assert {note, "special_orders_over_budget"} <= set(_flags(engine, pid)["notes"])
    with engine.begin() as conn:
        version = conn.execute(select(proposals.c.version).where(proposals.c.id == pid)).scalar_one()
        edit_line(conn, pid, 1, version, "user-buyer", qty=0)
    assert not {note, "special_orders_over_budget"} & set(_flags(engine, pid)["notes"])


def test_a_key_reused_with_other_content_is_refused_and_a_replay_still_answers(conn):
    first = create_order(conn, "shop-1", [NewLine(2, None, "Champú sintético")], idempotency_key="k1", now=NOW)
    line = _lines(conn, first)
    edit_order(conn, first, "shop-1", 1, {line.id: 4}, now=NOW)                  # a later edit does not break a replay
    assert create_order(conn, "shop-1", [NewLine(2, None, "Champú sintético")], idempotency_key="k1", now=NOW) == first
    for lines, day in (([NewLine(5, None, "Champú sintético")], None), ([NewLine(2, None, "Champú sintético")], NOW.date())):
        with pytest.raises(SpecialOrderError) as e:
            create_order(conn, "shop-1", lines, day, "k1", NOW)
        assert (e.value.code, e.value.status) == ("idempotency_key_reuse", 422)
    assert len(conn.execute(select(special_orders.c.id)).all()) == 1


def test_a_closed_order_cannot_be_edited_or_cancelled(conn):
    oid, _ = add_special_order(conn, [(1, 2, "received")], now=NOW)
    conn.execute(update(special_order_lines).values(received_qty=2, ordered_qty=2))
    assert hand_over(conn, oid, _lines(conn, oid).id, "shop-1", NOW)
    for change in (lambda: edit_order(conn, oid, "shop-1", 1, date_needed=NOW.date(), now=NOW), lambda: cancel(conn, oid, 1, "shop-1", now=NOW)):
        with pytest.raises(SpecialOrderError, match="special_order_conflict"):
            change()


def test_the_date_can_be_cleared_and_is_kept_when_not_sent(api, engine):
    c, sid = api
    _setup(engine, sid)
    o = c.post("/special-orders", json={"lines": [{"sku": "SYN-1", "qty": 1}], "date_needed": "2026-12-01"}, headers=h("shop")).json()
    url, line = f"/special-orders/{o['id']}", o["lines"][0]["id"]
    assert c.patch(url, json={"version": 1, "quantities": {line: 2}}, headers=h("shop")).json()["date_needed"] == "2026-12-01"
    assert c.patch(url, json={"version": 2, "date_needed": None}, headers=h("shop")).json()["date_needed"] is None


def test_the_customer_is_read_before_the_proposals_are_locked(api, engine, monkeypatch):
    c, sid = api
    _setup(engine, sid)
    o = _order(c, ("SYN-1", 1))
    calls = []
    monkeypatch.setattr(customers, "detail", lambda _c, ref: calls.append("siweb") or {"customer_ref": ref, "name": "Ana Sintética"})
    monkeypatch.setattr("special_orders.orders.lock_proposals", lambda _conn: calls.append("lock"))
    r = c.patch(f"/special-orders/{o['id']}", json={"version": 1, "customer_ref": 501}, headers=h("shop"))
    assert r.status_code == 200, r.text
    assert calls[:2] == ["siweb", "lock"]


def test_orders_changed_while_a_proposal_is_calculated_reach_it(api, engine):
    """T111: one registered, one lowered and one cancelled between the calculation and the storage."""
    from dataclasses import replace

    from proposals.generate import generate as calculate
    from proposals.generate import store

    c, sid = api
    _setup(engine, sid)
    gone, less = _order(c, ("SYN-1", 5)), _order(c, ("SYN-1", 4))
    inputs = c.app.state.inputs_provider.build(None, NOW.date())
    draft = calculate(replace(inputs, variants=(replace(inputs.variants[0], special_qty=9),)))
    with engine.begin() as conn:
        cancel(conn, gone["id"], 1, "user-shop", now=NOW)
        edit_order(conn, less["id"], "user-shop", 1, {less["lines"][0]["id"]: 3}, now=NOW)
    new = _order(c, ("SYN-1", 7))
    year, week, _ = NOW.date().isocalendar()
    with engine.begin() as conn:
        pid = store(conn, draft, "user-buyer", f"{year}-W{week:02d}", None, NOW)
    line = _line(engine, pid, 1)
    assert line.special_order_qty == 10
    assert {(o["order_id"], o["qty"]) for o in line.explanation["special_orders"]} == {(less["id"], 3), (new["id"], 7)}

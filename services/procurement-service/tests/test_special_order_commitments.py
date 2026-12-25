"""T089, T090, T091, T094 (feature 022): units already ordered or in an approved proposal stay consistent when the order changes afterwards."""

from datetime import timedelta
from decimal import Decimal

import pytest
from approvals.workflow import decide, submit
from builders import add_special_order, flat_forecast, inputs, offer, terms, variant
from conftest import NOW, add_supplier
from db.tables import special_order_allocations, special_order_lines
from mmi_common.auth import Principal
from orders.confirm import ConfirmLine, confirm_order
from orders.reconcile import Receipt, reconcile_receipts
from proposal_support import h
from proposals.edit import edit_line
from proposals.generate import generate, store
from special_orders import SpecialOrderError
from special_orders.orders import edit_order
from special_orders.states import attention, cancel, mark_received
from sqlalchemy import select
from test_orders import Blob, Users
from test_special_order_receipts import _approved, _lines

D = Decimal
APPROVER = Principal("approver-2", frozenset({"approver"}), NOW - timedelta(minutes=1))


def _submitted(conn, older, newer, line_qty=None):
    """A submitted proposal with two orders; ``line_qty`` is the quantity a buyer reduced the line to before submitting."""
    from dataclasses import replace

    from costs.rules import CostRules
    from costs.store import NewCost, add_version

    sa = add_supplier(conn, 1, "A")
    add_version(conn, NewCost(product_id=10, supplier_id=sa, cost_with_recargo=D("1.00"), source="siweb_product_supplier", actor="siweb-import"), CostRules(), NOW)
    o1, _ = add_special_order(conn, [(1, older, "pending")], now=NOW - timedelta(days=2))
    o2, _ = add_special_order(conn, [(1, newer, "pending")], now=NOW - timedelta(days=1))
    v = replace(variant(1, [offer(sa, "1.00")], flat_forecast(0.0)), special_qty=older + newer)
    pid = store(conn, generate(inputs([v], [terms(sa)]), 10), "buyer-1", "2026-W46", None, NOW)
    version = 1
    if line_qty is not None:
        version = edit_line(conn, pid, 1, 1, "buyer-1", qty=line_qty, now=NOW).version
    submit(conn, pid, "buyer-1", version, Users(), NOW)
    return pid, sa, o1, o2, version


def _partly_ordered(conn, tmp_path):
    """10 units asked for, 4 ordered from the supplier."""
    pid, sa, o1, _ = _approved(conn, 10, 1)
    confirm_order(conn, pid, sa, [ConfirmLine(1, 4, D("1.00"))], "buyer-1", Blob(tmp_path), NOW)
    line = _lines(conn, o1)
    assert (line.state, line.ordered_qty) == ("pending", 4)
    return o1, line.id


def test_lowering_an_order_to_what_was_ordered_makes_it_ordered_and_the_receipt_matches(conn, tmp_path):
    o1, lid = _partly_ordered(conn, tmp_path)
    edit_order(conn, o1, "shop-1", 1, {lid: 4}, now=NOW)
    assert (_lines(conn, o1).state, _lines(conn, o1).flags) == ("ordered", [])
    reconcile_receipts(conn, [Receipt(100, 1, 4, None)], NOW)
    assert (_lines(conn, o1).state, _lines(conn, o1).received_qty) == ("received", 4)


def test_lowering_an_order_whose_ordered_units_are_here_makes_it_received(conn, tmp_path):
    o1, lid = _partly_ordered(conn, tmp_path)
    reconcile_receipts(conn, [Receipt(100, 1, 4, None)], NOW)
    assert _lines(conn, o1).state == "pending"
    edit_order(conn, o1, "shop-1", 1, {lid: 4}, now=NOW)
    assert _lines(conn, o1).state == "received"


def test_an_order_never_goes_below_the_units_already_ordered(conn, tmp_path):
    o1, lid = _partly_ordered(conn, tmp_path)
    with pytest.raises(SpecialOrderError, match="special_order_line_locked"):
        edit_order(conn, o1, "shop-1", 1, {lid: 3}, now=NOW)
    assert _lines(conn, o1).qty == 10


def test_an_order_never_goes_below_the_units_of_an_approved_proposal(conn):
    _pid, _sa, o1, _ = _approved(conn, 10, 1)
    with pytest.raises(SpecialOrderError, match="special_order_line_locked"):
        edit_order(conn, o1, "shop-1", 1, {_lines(conn, o1).id: 9}, now=NOW)
    edit_order(conn, o1, "shop-1", 1, {_lines(conn, o1).id: 12}, now=NOW)            # asking for more is always possible
    assert _lines(conn, o1).qty == 12


def test_an_order_lowered_while_submitted_never_takes_more_than_it_asks_for(conn, tmp_path):
    pid, sa, o1, _o2, version = _submitted(conn, 10, 1)
    edit_order(conn, o1, "shop-1", 1, {_lines(conn, o1).id: 4}, now=NOW)
    decide(conn, pid, APPROVER, version, now=NOW)
    confirm_order(conn, pid, sa, [ConfirmLine(1, 11, D("1.00"))], "buyer-1", Blob(tmp_path), NOW)
    assert (_lines(conn, o1).state, _lines(conn, o1).ordered_qty) == ("ordered", 4)      # the other 6 are normal stock


def test_approval_works_when_an_uncovered_order_was_cancelled_after_the_submission(conn):
    pid, _sa, o1, o2, version = _submitted(conn, 6, 4, line_qty=6)
    cancel(conn, o2, 1, "shop-1", now=NOW)
    decide(conn, pid, APPROVER, version, now=NOW)
    alloc = {a.line_id: a.qty for a in conn.execute(select(special_order_allocations)).all()}
    assert alloc == {_lines(conn, o1).id: 6}
    assert (_lines(conn, o1).state, _lines(conn, o2).state) == ("in_proposal", "cancelled")


def test_a_cancelled_order_loses_its_units_before_an_open_one(conn):
    pid, _sa, o1, o2, version = _submitted(conn, 6, 4, line_qty=6)
    cancel(conn, o1, 1, "shop-1", now=NOW)                                             # the oldest: by date alone the open order would lose its units
    decide(conn, pid, APPROVER, version, now=NOW)
    alloc = {a.line_id: a.qty for a in conn.execute(select(special_order_allocations)).all()}
    assert alloc[_lines(conn, o2).id] == 4
    assert (_lines(conn, o2).state, _lines(conn, o2).flags) == ("in_proposal", [])


def test_units_waiting_a_week_for_their_supplier_order_are_listed(conn, tmp_path):
    pid, sa, o1, o2 = _approved(conn, 2, 3)
    assert attention(conn, NOW + timedelta(days=6)) == []
    late = attention(conn, NOW + timedelta(days=8))
    assert [(x["order_id"], x["qty"], x["reason"]) for x in late] == [(o1, 2, "not_confirmed"), (o2, 3, "not_confirmed")]
    confirm_order(conn, pid, sa, [ConfirmLine(1, 5, D("1.00"))], "buyer-1", Blob(tmp_path), NOW + timedelta(days=8))
    assert attention(conn, NOW + timedelta(days=9)) == []


def test_units_of_a_partly_ordered_line_can_be_marked_received_up_to_what_was_ordered(conn, tmp_path):
    o1, lid = _partly_ordered(conn, tmp_path)
    with pytest.raises(SpecialOrderError, match="special_order_invalid_line"):
        mark_received(conn, o1, lid, 5, "shop-1", NOW)
    mark_received(conn, o1, lid, 3, "shop-1", NOW)
    assert (_lines(conn, o1).state, _lines(conn, o1).received_qty) == ("pending", 3)
    mark_received(conn, o1, lid, 1, "shop-1", NOW)
    with pytest.raises(SpecialOrderError, match="special_order_line_locked"):          # nothing left on its way
        mark_received(conn, o1, lid, 1, "shop-1", NOW)


def test_the_confirmation_takes_the_proposal_line_and_shows_in_the_proposal(api, engine):
    from proposal_support import approve_flow
    from proposal_support import generate as gen
    from test_special_order_draft import _order, _setup

    c, sid = api
    _setup(engine, sid)
    pid = gen(c)
    _order(c, ("SYN-1", 2))
    approve_flow(c, pid)
    p = c.get(f"/proposals/{pid}", headers=h("viewer")).json()
    assert p["supplier_groups"][0]["confirmed_at"] is None
    url, line = f"/proposals/{pid}/orders/{sid}/confirm", p["lines"][0]
    unknown = c.post(url, json={"lines": [{"line_id": "nope", "qty": 1, "cost_with_recargo": "1"}]}, headers=h("buyer"))
    assert (unknown.status_code, unknown.json()["detail"]) == (409, "line_not_in_proposal")
    assert c.post(url, json={"lines": [{"variant_id": 1, "qty": 1, "cost_with_recargo": "1"}]}, headers=h("buyer")).status_code == 422
    body = {"lines": [{"line_id": line["id"], "qty": line["qty"], "cost_with_recargo": "1.00"}]}
    assert c.post(url, json=body, headers=h("buyer")).status_code == 201
    assert c.get(f"/proposals/{pid}", headers=h("viewer")).json()["supplier_groups"][0]["confirmed_at"]
    with engine.connect() as conn:
        assert conn.execute(select(special_order_lines.c.state)).scalar_one() == "ordered"
    again = c.post(url, json=body, headers=h("buyer"))
    assert (again.status_code, again.json()["detail"]) == (409, "already_confirmed")

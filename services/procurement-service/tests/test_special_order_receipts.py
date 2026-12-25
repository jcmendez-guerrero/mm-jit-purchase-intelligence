"""T033 (feature 022, research R5): confirming a supplier order and receiving it moves special-order lines, oldest orders first."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from approvals.workflow import decide, submit
from builders import add_special_order, flat_forecast, inputs, offer, terms, variant
from conftest import NOW, add_supplier
from db.tables import special_order_allocations, special_order_lines
from mmi_common.auth import Principal
from orders.confirm import ConfirmLine, confirm_order
from orders.reconcile import Receipt, reconcile_receipts
from proposals.generate import generate, store
from special_orders import open_special_qty
from special_orders.states import mark_received
from sqlalchemy import select
from test_orders import Blob, Users

D = Decimal


def _approved(conn, older, newer):
    """An approved proposal for variant 1 that carries two special orders (``older`` and ``newer`` units, registered in that order)."""
    sa = add_supplier(conn, 1, "A")
    o1, _ = add_special_order(conn, [(1, older, "pending")], now=NOW - timedelta(days=2))
    o2, _ = add_special_order(conn, [(1, newer, "pending")], now=NOW - timedelta(days=1))
    v = replace(variant(1, [offer(sa, "1.00")], flat_forecast(0.0)), special_qty=older + newer)
    pid = store(conn, generate(inputs([v], [terms(sa)]), 10), "buyer-1", "2026-W46", None, NOW)
    submit(conn, pid, "buyer-1", 1, Users(), NOW)
    decide(conn, pid, Principal("approver-2", frozenset({"approver"}), NOW - timedelta(minutes=1)), 1, now=NOW)
    return pid, sa, o1, o2


def _lines(conn, order_id):
    return conn.execute(select(special_order_lines).where(special_order_lines.c.order_id == order_id)).first()


def test_confirmation_orders_the_oldest_first_and_a_partial_receipt_covers_it_first(conn, tmp_path):
    pid, sa, o1, o2 = _approved(conn, 2, 3)
    assert {_lines(conn, o).state for o in (o1, o2)} == {"in_proposal"}
    res = confirm_order(conn, pid, sa, [ConfirmLine(1, 4, D("1.00"))], "buyer-1", Blob(tmp_path), NOW)   # only 4 of 5 ordered
    a, b = _lines(conn, o1), _lines(conn, o2)
    assert (a.state, a.ordered_qty) == ("ordered", 2) and (b.state, b.ordered_qty, b.flags) == ("pending", 2, ["partly_ordered"])
    assert open_special_qty(conn) == {1: 1}                         # the unit not ordered returns to the next proposal; ordered units never do
    assert set(conn.execute(select(special_order_allocations.c.inbound_order_id)).scalars()) == {res.order_id}
    reconcile_receipts(conn, [Receipt(100, 1, 3, None)], NOW)
    a, b = _lines(conn, o1), _lines(conn, o2)
    assert (a.state, a.received_qty) == ("received", 2) and b.received_qty == 1


def test_a_receipt_beyond_the_ordered_units_is_normal_stock(conn, tmp_path):
    pid, sa, _, _ = _approved(conn, 1, 1)
    confirm_order(conn, pid, sa, [ConfirmLine(1, 6, D("1.00"))], "buyer-1", Blob(tmp_path), NOW)      # pack rounding: 6 ordered for 2 asked
    reconcile_receipts(conn, [Receipt(101, 1, 6, None)], NOW)
    rows = conn.execute(select(special_order_lines.c.received_qty)).scalars().all()
    assert sorted(rows) == [1, 1]                                    # the 4 extra units are never assigned to an order


def test_manual_receipt_when_matching_failed(conn, tmp_path):
    pid, sa, o1, _ = _approved(conn, 2, 1)
    confirm_order(conn, pid, sa, [ConfirmLine(1, 3, D("1.00"))], "buyer-1", Blob(tmp_path), NOW)
    line = _lines(conn, o1)
    mark_received(conn, o1, line.id, 1, "shop-1", NOW)
    assert (_lines(conn, o1).state, _lines(conn, o1).received_qty) == ("ordered", 1)
    mark_received(conn, o1, line.id, 1, "shop-1", NOW)
    assert _lines(conn, o1).state == "received"

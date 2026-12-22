"""T019 (feature 022, FR-012, research R6): units received for open orders are not available stock."""

from datetime import date

from builders import add_special_order
from conftest import add_supplier
from proposals.inputs import InputsProvider
from test_inputs import ELIGIBLE, Src, cost, fc, stock, sv

TODAY = date(2026, 11, 9)


def test_received_units_for_open_orders_are_subtracted_from_on_hand(conn):
    s = add_supplier(conn, 1, "A")
    cost(conn, s, 10, "2.00")
    cost(conn, s, 20, "2.00")
    add_special_order(conn, [(1, 3, "received"), (1, 2, "handed_over"), (2, 9, "received")])
    got = {v.variant_id: v.on_hand for v in InputsProvider(Src(stock(sv(1, 10, on_hand=5), sv(2, 20, on_hand=4))), Src(fc(v1=ELIGIBLE, v2=ELIGIBLE))).build(conn, TODAY).variants}
    assert got == {1: 2, 2: 0}                                          # handed-over units are gone from the shelf already; never below zero

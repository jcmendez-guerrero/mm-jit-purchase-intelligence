"""T016 (feature 022, research R3): special-order units add to the calculated need and reach the proposal."""

from dataclasses import replace
from datetime import date

from builders import add_special_order, fallback_forecast, inputs, offer, variant
from conftest import add_supplier
from policies.stocking import save_stocking
from proposals.generate import RULE_VERSIONS, generate
from proposals.inputs import InputsProvider
from proposals.model import inputs_hash
from proposals.targets import compute_target
from test_inputs import ELIGIBLE, Src, cost, fc, stock, sv

TODAY = date(2026, 11, 9)


def test_special_units_add_to_the_need_after_floors_and_caps():
    v = variant(1, [offer("s", "1.00")], on_hand=100)                 # plenty of stock: no calculated need
    assert compute_target(v, 3).need == 0
    assert compute_target(replace(v, special_qty=2), 3).need == 2
    capped = replace(variant(2, [offer("s", "1.00")], on_hand=0), max_units=3)
    base = compute_target(capped, 3).need
    assert compute_target(replace(capped, special_qty=4), 3).need == base + 4   # a policy cap never eats into what a customer asked for
    floored = replace(variant(3, [offer("s", "1.00")], fallback_forecast(0, 0)), floor_units=2)
    assert compute_target(replace(floored, special_qty=1), 3).need == compute_target(floored, 3).need + 1


def test_the_inputs_hash_changes_with_special_units():
    v = variant(1, [offer("s", "1.00")])
    assert inputs_hash(inputs([v]), RULE_VERSIONS) != inputs_hash(inputs([replace(v, special_qty=1)]), RULE_VERSIONS)


def test_special_units_are_never_deferred_by_a_budget_cap():
    v = replace(variant(1, [offer("s", "10.00")], on_hand=100), special_qty=3)
    d = generate(inputs([v], budget="1"))
    assert [(ln.variant_id, ln.qty) for ln in d.lines] == [(1, 3)] and d.deferred == ()
    assert "special_orders_over_budget" in d.notes                     # the shortfall is shown; the buyer decides


def test_on_request_and_forecast_less_products_are_included_only_with_special_units(conn):
    s = add_supplier(conn, 1, "A")
    for pid in (10, 20, 30):
        cost(conn, s, pid, "2.00")
    save_stocking(conn, 1, "on_request", 0, "b")
    src = Src(stock(sv(1, 10), sv(2, 20), sv(3, 30)))
    prov = InputsProvider(src, Src(fc(v3=ELIGIBLE)))
    assert {v.variant_id for v in prov.build(conn, TODAY).variants} == {3}
    add_special_order(conn, [(1, 2, "pending"), (2, 1, "in_proposal"), (2, 1, "pending")])
    add_special_order(conn, [(2, 3, "ordered"), (None, 1, "pending_link"), (3, 5, "cancelled")])
    got = {v.variant_id: v.special_qty for v in InputsProvider(src, Src(fc(v3=ELIGIBLE))).build(conn, TODAY).variants}
    assert got == {1: 2, 2: 2, 3: 0}                                   # ordered, uncatalogued and cancelled lines add nothing


def test_two_orders_for_one_product_make_one_line_with_the_total():
    v = replace(variant(1, [offer("s", "1.00", pack=6)], on_hand=100), special_qty=1 + 2)
    d = generate(inputs([v]))
    assert [(ln.variant_id, ln.qty) for ln in d.lines] == [(1, 6)]     # pack rounding applies to the total; the surplus is normal stock
    assert d.lines[0].explanation["special_qty"] == 3

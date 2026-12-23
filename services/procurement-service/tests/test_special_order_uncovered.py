"""T055 (feature 022, US4): a reduced line warns about the orders it leaves uncovered; approval returns them to pending, newest first;
orders the buyer must act on are listed with a reason (FR-010, FR-011)."""

from builders import add_special_order
from conftest import add_product
from db.tables import special_order_allocations, special_order_lines
from proposal_support import approve_flow, generate, h
from sqlalchemy import select
from test_special_order_draft import _line, _order, _setup


def test_a_reduction_names_the_newest_orders_and_approval_releases_them(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    old = _order(c, ("SYN-1", 4))
    new = _order(c, ("SYN-1", 4))
    line = _line(engine, pid, 1)
    version = c.get(f"/proposals/{pid}", headers=h("viewer")).json()["version"]
    r = c.patch(f"/proposals/{pid}/lines/{line.id}", json={"qty": 6}, headers=h("buyer", **{"If-Match": str(version)}))
    assert r.status_code == 200, r.text
    assert "uncovered_special_orders" in r.json()["warnings"]
    assert [(u["order_id"], u["qty"]) for u in r.json()["uncovered_special_orders"]] == [(new["id"], 2)]
    approve_flow(c, pid)
    with engine.connect() as conn:
        alloc = {a.line_id: a.qty for a in conn.execute(select(special_order_allocations)).all()}
        lines = {ln.order_id: ln for ln in conn.execute(select(special_order_lines)).all()}
    assert alloc == {lines[old["id"]].id: 4, lines[new["id"]].id: 2}
    assert "uncovered" in lines[new["id"]].flags and lines[new["id"]].state == "in_proposal"
    assert _line(engine, pid, 1).special_order_qty == 6


def test_a_line_cut_to_zero_sends_its_orders_back_to_pending_at_approval(api, engine):
    c, sid = api
    _setup(engine, sid)
    pid = generate(c)
    order = _order(c, ("SYN-1", 2))
    line = _line(engine, pid, 1)
    version = c.get(f"/proposals/{pid}", headers=h("viewer")).json()["version"]
    assert c.patch(f"/proposals/{pid}/lines/{line.id}", json={"qty": 0}, headers=h("buyer", **{"If-Match": str(version)})).status_code == 200
    approve_flow(c, pid)
    got = c.get(f"/special-orders/{order['id']}", headers=h("shop")).json()["lines"][0]
    assert got["state"] == "pending"
    assert {x["reason"] for x in c.get("/special-orders/attention", headers=h("buyer")).json()["lines"]} == {"uncovered"}


def test_the_attention_list_gives_a_reason_and_is_for_buyers(api, engine):
    c, sid = api
    _setup(engine, sid)
    with engine.begin() as conn:
        add_product(conn, 3, 30, sku="SYN-3")                 # no supplier cost at all
        add_special_order(conn, [(None, 1, "pending_link", "Pienso sin catalogar")], customer=(501, "Ana Sintetica"))
        add_special_order(conn, [(3, 3, "pending")])
        add_special_order(conn, [(2, 4, "pending")])          # has an offer: not listed
    assert c.get("/special-orders/attention", headers=h("shop")).status_code == 403
    out = c.get("/special-orders/attention", headers=h("buyer")).json()["lines"]
    assert sorted(x["reason"] for x in out) == ["no_supplier_or_cost", "pending_link"]
    assert "Ana" not in str(out) and "Pienso" not in str(out)

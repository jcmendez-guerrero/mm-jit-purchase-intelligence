"""T063 (feature 022, plan performance goals): with 3,000 synthetic orders the "Pedidos" list and its search answer in under 1 s,
and registering an order (including the draft update) takes under 1 s. Measured through the HTTP route on the test database."""

import time
import uuid
from datetime import UTC, datetime, timedelta

from db.tables import special_order_lines, special_orders
from proposal_support import generate, h
from sqlalchemy import insert
from test_special_order_draft import _order, _setup

ORDERS = 3000
BUDGET_S = 1.0


def _bulk(engine):
    start = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)
    orders, lines = [], []
    for i in range(ORDERS):
        oid, at = str(uuid.uuid4()), start + timedelta(minutes=i)
        closed = i % 3 == 0
        orders.append({"id": oid, "version": 1, "registered_by": "shop-1", "registered_at": at, "date_needed": None, "customer_ref": 1000 + i % 400,
                       "customer_name": f"Cliente Sintético {i % 400}", "customer_state": "blocked" if closed else "active", "updated_by": "shop-1",
                       "updated_at": at, "closed_at": at if closed else None})
        lines.append({"id": str(uuid.uuid4()), "order_id": oid, "variant_id": 1, "description": None, "qty": 1 + i % 4,
                      "state": "handed_over" if closed else "pending", "ordered_qty": 0, "received_qty": 0, "handed_over_qty": 0, "flags": [],
                      "state_changed_by": "shop-1", "state_changed_at": at})
    with engine.begin() as conn:
        conn.execute(insert(special_orders), orders)
        conn.execute(insert(special_order_lines), lines)


def _timed(fn):
    t = time.perf_counter()
    r = fn()
    return time.perf_counter() - t, r


def test_list_search_and_registration_stay_within_budget(api, engine):
    c, sid = api
    _setup(engine, sid)
    generate(c)
    _bulk(engine)
    took, r = _timed(lambda: c.get("/special-orders", headers=h("shop")))
    assert r.status_code == 200 and r.json()["total"] >= ORDERS and took < BUDGET_S, took
    took, r = _timed(lambda: c.get("/special-orders", params={"q": "sintético 17"}, headers=h("shop")))
    assert r.status_code == 200 and took < BUDGET_S, took
    took, _ = _timed(lambda: _order(c, ("SYN-1", 2)))
    assert took < BUDGET_S, took

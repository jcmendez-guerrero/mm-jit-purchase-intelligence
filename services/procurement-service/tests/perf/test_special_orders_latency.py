"""T063 (feature 022, plan performance goals): with 3,000 synthetic orders the "Pedidos" list and its search answer in under 1 s,
and registering an order (including the draft update) takes under 1 s. Measured through the HTTP route on the test database."""

import os
import socket
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from db.tables import special_order_lines, special_orders
from proposal_support import generate, h
from special_orders.customers import HttpContactsApi
from sqlalchemy import insert
from test_special_order_draft import _order, _setup

ORDERS = 3000
BUDGET_S = 1.0
CUSTOMER_BUDGET_S = 5.0
ROOT = Path(__file__).resolve().parents[4]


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


def _writer_cold_start() -> float:
    """Seconds from starting the writer's real process until it answers a request (401: no token), as when it has scaled to zero."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("MMI_", "SIWEB_"))} | {"PYTHONPATH": os.pathsep.join(["src", str(ROOT / "packages/contracts/python")]), "MMI_ENV": "dev"}
    t = time.perf_counter()
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--port", str(port), "--log-level", "warning"], cwd=ROOT / "services/siweb-cost-writer", env=env)
    try:
        while time.perf_counter() - t < 30:
            try:
                assert httpx.get(f"http://127.0.0.1:{port}/internal/contacts/search", params={"q": "ana"}).status_code == 401
                return time.perf_counter() - t
            except httpx.ConnectError:
                time.sleep(0.05)
        raise AssertionError("the writer did not start")
    finally:
        proc.terminate()
        proc.wait(10)


def test_customer_search_answers_within_5_seconds_with_the_writer_scaled_to_zero(api):
    """shortcut: measures the process start on this machine, not the replica scheduling and image pull of Azure; time it there in Gate 0 (T040)."""
    c, _ = api
    cold = _writer_cold_start()

    def held(_request: httpx.Request) -> httpx.Response:       # the platform holds the request until the replica is up
        time.sleep(cold)
        return httpx.Response(200, json={"matches": [{"customer_ref": 501, "name": "Ana Sintética", "phone_masked": None, "email_masked": None}]})

    c.app.state.contacts = HttpContactsApi("http://writer.test", lambda: "t", httpx.Client(transport=httpx.MockTransport(held), timeout=20))
    try:
        took, r = _timed(lambda: c.get("/customers/search", params={"q": "ana"}, headers=h("shop")))
    finally:
        c.app.state.contacts = None
    assert r.status_code == 200 and r.json()["matches"][0]["customer_ref"] == 501 and took < CUSTOMER_BUDGET_S, (cold, took)

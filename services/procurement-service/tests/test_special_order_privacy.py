"""T060 (feature 022, SC-006, FR-025): a full synthetic special-order journey leaves no customer name, phone, e-mail or order
description in logs, proposal exports, queue messages or the audit, and sends nothing to suppliers, customers or the ERP."""

import logging

from db.tables import audit_events, outbox
from proposal_support import approve_flow, generate, h
from sqlalchemy import select
from test_special_order_customers import FakeContacts
from test_special_order_draft import _order, _setup

SECRETS = ("Ana Sintetica", "600000001", "ana@example.invalid", "Pienso hipoalergénico sin catalogar")


def test_the_journey_leaks_no_customer_data_and_sends_nothing(api, engine, caplog, outbound):
    caplog.set_level(logging.DEBUG)
    c, sid = api
    _setup(engine, sid)
    c.app.state.contacts = FakeContacts()
    pid = generate(c)
    order = _order(c, ("SYN-1", 2))
    loose = c.post("/special-orders", json={"lines": [{"description": SECRETS[3], "qty": 1}]}, headers=h("shop")).json()
    c.get("/customers/search", params={"q": "ana"}, headers=h("shop"))
    c.get("/customers/501", headers=h("shop"))
    assert c.patch(f"/special-orders/{order['id']}", json={"version": order["version"], "customer_ref": 501}, headers=h("shop")).status_code == 200
    c.get("/special-orders", params={"q": "ana"}, headers=h("buyer"))
    c.get("/special-orders/attention", headers=h("buyer"))
    approve_flow(c, pid)
    exports = [c.get(f"/proposals/{pid}/export?format={f}", headers=h("buyer")).content for f in ("csv", "xlsx")]
    with engine.connect() as conn:
        audit = " ".join(f"{r.before} {r.after}" for r in conn.execute(select(audit_events)).all())
        queue = " ".join(str(tuple(r)) for r in conn.execute(select(outbox)).all())
    for s in SECRETS:
        assert s not in caplog.text and s not in audit and s not in queue, s
        assert all(s.encode() not in e for e in exports), s
    assert loose["lines"][0]["description"] == SECRETS[3]          # shown to the person handling the order, nowhere else
    assert outbound == []

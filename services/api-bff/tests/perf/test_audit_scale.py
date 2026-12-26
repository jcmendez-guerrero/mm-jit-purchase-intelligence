"""Feature 023 (T070, SC-004): with 50,000 audit entries any page of the access audit answers in less than one second. Synthetic data."""

import time

from audit import verify_chain
from db.tables import audit_events
from fastapi.testclient import TestClient
from generator.large import audit_entries
from main import app
from routes.policies import POLICY_PATHS
from sqlalchemy import insert
from tests_support import admin_headers

BUDGET_SECONDS = 1.0


def test_any_page_of_fifty_thousand_entries_answers_within_a_second(role_store):
    rows = audit_entries()
    with role_store.engine.begin() as c:
        c.execute(insert(audit_events), rows)
    with role_store.engine.connect() as c:
        assert verify_chain(c).ok                                       # the generator chains the entries as the gateway does
    client, headers = TestClient(app), admin_headers()
    for params in ({"page": 1}, {"page": 1000}, {"page": 250, "page_size": 200, "version": "50000"}, {"page": 60, "outcome": "refused"}, {"page": 1, "actor": "user-synthetic-01"},
                   {"page": 2, "sort": "time", "order": "asc"}, {"page": 1, "from": "2026-01-01T00:00:00Z", "to": "2026-02-01T00:00:00Z"}):
        start = time.perf_counter()
        res = client.get("/api/admin/audit", params=params, headers=headers)
        took = time.perf_counter() - start
        assert res.status_code == 200 and res.json()["items"] and res.json()["page_info"]["total_all"] == 50_000
        assert took < BUDGET_SECONDS, (params, took)
    start = time.perf_counter()
    newest, total = role_store.refusals(POLICY_PATHS, 5000)
    assert time.perf_counter() - start < BUDGET_SECONDS
    assert total == sum(any(p in r["entity_id"] for p in POLICY_PATHS) for r in rows) > 5000 == len(newest)

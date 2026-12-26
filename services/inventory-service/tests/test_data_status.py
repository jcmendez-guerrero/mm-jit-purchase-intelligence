"""Feature 023 (T024): what the screens can truthfully say about the ERP data (specs/023-first-real-data-visible/data-model.md)."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import api.status
import jsonschema
import pytest
from conftest import auth
from db.tables import products, sync_status
from sqlalchemy import insert

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
SCHEMA = json.loads((Path(__file__).resolve().parents[3] / "packages/contracts/dto/data_status.v1.schema.json").read_text())


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(api.status, "utc_now", lambda: NOW)


def store(engine, *rows):
    """Each row: kind, state, hours since the last run, hours since the last success (None: never), first load done."""
    with engine.begin() as c:
        for kind, state, run, success, first in rows:
            c.execute(insert(sync_status).values(kind=kind, state=state, last_run_at=NOW - timedelta(hours=run),
                                                 last_success_at=None if success is None else NOW - timedelta(hours=success), first_load_done=first))


def ask(client, role="viewer"):
    r = client.get("/status/data", headers=auth(role))
    assert r.status_code == 200
    jsonschema.validate(r.json(), SCHEMA, cls=jsonschema.Draft202012Validator, format_checker=jsonschema.FormatChecker())
    return r.json()


@pytest.mark.parametrize(("rows", "state"), [
    ([], "never"),
    ([("products", "committed", 1, 1, True), ("lots", "partial", 1, None, False)], "loading"),
    ([("products", "committed", 1, 1, True), ("lots", "partial", 1, 20, True)], "complete"),
    ([("products", "failed", 1, 20, True)], "failing"),
    ([("products", "blocked", 1, None, False)], "failing"),                                        # reported, never succeeded: not "never"
    ([("products", "committed", 1, 1, True), ("lots", "failed", 1, None, False)], "failing"),      # tested before "loading"
    ([("products", "committed", 30, 30, True)], "complete"),
    ([("products", "committed", 30.01, 30.01, True)], "failing"),
    ([("products", "committed", 90, 90, True), ("lots", "committed", 1, 1, True)], "complete"),    # the newest report counts
])
def test_each_state(client, engine, rows, state):
    store(engine, *rows)
    assert ask(client)["state"] == state


def test_the_date_is_the_oldest_success(client, engine):
    store(engine, ("products", "failed", 1, 20, True), ("lots", "committed", 2, 2, True), ("variants", "blocked", 3, None, False))
    assert ask(client) == {"state": "failing", "as_of": (NOW - timedelta(hours=20)).isoformat()}


def test_nothing_ever_succeeded_gives_no_date(client, engine):
    store(engine, ("products", "blocked", 1, None, False))
    assert ask(client)["as_of"] is None


def test_products_loaded_without_a_collection_are_complete(client, engine):
    with engine.begin() as c:
        c.execute(insert(products).values(external_id=9101, name="Producto sintético"))
    assert ask(client) == {"state": "complete", "as_of": None}


@pytest.mark.parametrize("role", ["viewer", "buyer", "approver", "admin", "shop"])
def test_any_role_may_ask(client, role):
    assert ask(client, role)["state"] == "never"


def test_an_anonymous_call_is_refused(client):
    assert client.get("/status/data").status_code == 401

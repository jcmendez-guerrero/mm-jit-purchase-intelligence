"""T042 (feature 022): the contact creation rules, the timeout recovery and what reaches the audit."""

import logging
from datetime import UTC, datetime, timedelta

import pytest
from contacts.allowlist import PROVISIONAL, ContactAllowlist
from contacts.client import ContactsClient
from contacts.flow import ContactError, ContactsService
from db.tables import writer_audit
from fastapi.testclient import TestClient
from mmi_common.logging import configure_logging
from siweb_mock.state import TOKEN
from sqlalchemy import select
from writer.client import StaticToken, TransientError

NOW = datetime(2026, 11, 9, 10, 0, tzinfo=UTC)


@pytest.fixture
def svc(mock_siweb, engine):
    _, http = mock_siweb
    return ContactsService(ContactsClient(http, "http://mock.test", ContactAllowlist("mock.test", PROVISIONAL, allow_http=True), StaticToken(TOKEN)), engine)


def _create(svc, **kw):
    args = {"name": "Carla Sintética", "phone": "600000009", "email": None, "actor_ref": "shop-1", "mfa_auth_time": NOW - timedelta(minutes=1),
            "lookup_done_at": NOW - timedelta(minutes=1), "now": NOW, **kw}
    return svc.create(**args)


def test_search_returns_customers_only_with_masked_contact_data(svc):
    found = svc.search("sintétic")
    assert [m["name"] for m in found] == ["Ana Sintética"]                 # the supplier with the same word is never returned
    assert found[0]["phone_masked"] == "••••••001" and found[0]["email_masked"] == "a•••@example.invalid"


def test_creation_needs_fresh_mfa_a_recent_lookup_and_a_phone_or_email(svc, mock_siweb):
    app, _ = mock_siweb
    for kw, code in (({"mfa_auth_time": NOW - timedelta(minutes=6)}, "auth_mfa_stale"), ({"lookup_done_at": NOW - timedelta(minutes=6)}, "request_invalid"),
                     ({"phone": None}, "request_invalid"), ({"name": " "}, "request_invalid")):
        with pytest.raises(ContactError, match=code):
            _create(svc, **kw)
    assert app.state.mock.writes() == []                                 # refused before any request was built
    out = _create(svc)
    assert out["name"] == "Carla Sintética" and len(app.state.mock.writes()) == 1


def test_a_lost_answer_is_followed_by_a_search_and_never_a_second_creation(svc, mock_siweb, engine):
    app, _ = mock_siweb
    app.state.mock.config.timeout_after_create = True
    out = _create(svc)
    assert out["customer_ref"] and len(app.state.mock.writes()) == 1
    assert sum(1 for c in app.state.mock.contacts if c["phone"] == "600000009") == 1
    with engine.connect() as conn:
        rows = conn.execute(select(writer_audit)).all()
    assert [(r.action, r.detail) for r in rows] == [("contact.created", {"customer_ref": out["customer_ref"], "recovered": True})]


def test_nothing_typed_reaches_logs_or_audit(svc, engine, caplog):
    configure_logging()                                            # as the service starts: it silences httpx, which prints whole URLs
    logging.getLogger().addHandler(caplog.handler)
    caplog.set_level(logging.DEBUG)
    _create(svc)
    with engine.connect() as conn:
        audit = " ".join(str(tuple(r)) for r in conn.execute(select(writer_audit)).all())
    for secret in ("Carla", "600000009"):
        assert secret not in caplog.text and secret not in audit


def test_disabled_or_unreachable_answers_customers_unavailable(engine, svc, mock_siweb):
    with pytest.raises(ContactError, match="customers_unavailable"):
        ContactsService(None, engine).search("ana")
    mock_siweb[0].state.mock.config.fail_next_contacts = 1
    with pytest.raises(ContactError, match="customers_unavailable"):
        svc.search("ana")
    tbd = ContactsService(ContactsClient(mock_siweb[1], "http://mock.test", ContactAllowlist("mock.test", allow_http=True), StaticToken(TOKEN)), engine)
    with pytest.raises(ContactError, match="customers_unavailable"):
        tbd.search("ana")
    assert mock_siweb[0].state.mock.request_log[-1]["query"] == {"q": "ana"}   # only the failing mock call: the TBD service sent nothing


def test_internal_routes_need_a_service_token():
    from main import app

    c = TestClient(app)
    assert c.get("/internal/contacts/search", params={"q": "ana"}).status_code == 401
    assert c.post("/internal/contacts", json={}).status_code in (401, 422)


def _audit_rows(engine):
    with engine.connect() as conn:
        return [(r.action, r.detail) for r in conn.execute(select(writer_audit).order_by(writer_audit.c.id)).all()]


def _fail_creation(svc, monkeypatch):
    def lost(*_a):
        raise TransientError("timeout")

    monkeypatch.setattr(svc.client, "create", lost)


def test_every_attempt_is_audited_with_its_outcome_and_no_personal_data(svc, engine, monkeypatch):
    with pytest.raises(ContactError):
        _create(svc, mfa_auth_time=NOW - timedelta(minutes=6))
    _fail_creation(svc, monkeypatch)
    with pytest.raises(ContactError):
        _create(svc)
    with pytest.raises(ContactError):
        _create(ContactsService(None, engine))
    assert _audit_rows(engine) == [("contact.create_refused", {"outcome": "auth_mfa_stale"}), ("contact.create_failed", {"outcome": "customers_unavailable"}),
                                   ("contact.create_failed", {"outcome": "customers_unavailable"})]


def test_a_failed_creation_never_returns_another_person_with_the_same_phone(svc, monkeypatch):
    _fail_creation(svc, monkeypatch)
    with pytest.raises(ContactError, match="customers_unavailable"):
        _create(svc, phone="600000001")                                  # that phone belongs to another synthetic customer


def test_a_second_attempt_returns_the_customer_the_first_one_created(svc, mock_siweb):
    app, _ = mock_siweb
    first = _create(svc)
    assert _create(svc) == first and len(app.state.mock.writes()) == 1


def test_nothing_is_created_when_the_lookup_before_it_fails(svc, mock_siweb):
    app, _ = mock_siweb
    app.state.mock.config.fail_next_contacts = 1
    with pytest.raises(ContactError, match="customers_unavailable"):
        _create(svc)
    assert app.state.mock.writes() == []

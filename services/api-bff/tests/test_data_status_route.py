"""Feature 023 (T025): any office role reads the data status, unchanged."""

from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient
from routes.api import get_inventory_client
from tests_support import headers_for

STATUS = {"state": "failing", "as_of": "2026-12-20T02:00:00+00:00"}


@pytest.fixture
def inv():
    from main import app

    mock = AsyncMock()
    mock.forward.return_value = STATUS
    app.dependency_overrides[get_inventory_client] = lambda: mock
    yield mock
    app.dependency_overrides.clear()


def ask(headers=None):
    from main import app

    return TestClient(app).get("/api/data-status", headers=headers)


@pytest.mark.parametrize("role", ["viewer", "buyer", "approver", "admin"])
def test_any_office_role_receives_the_answer_unchanged(role_store, inv, role):
    r = ask(headers_for("u", [role]))
    assert r.status_code == 200 and r.json() == STATUS
    assert inv.forward.call_args.args == ("GET", "/status/data") and inv.forward.call_args.kwargs["user_id"] == "u"


def test_a_shop_only_user_is_refused(role_store, inv):
    assert ask(headers_for("u", ["shop"])).status_code == 403 and inv.forward.call_count == 0


def test_an_anonymous_call_is_refused(role_store, inv):
    assert ask().status_code == 401 and inv.forward.call_count == 0


def test_an_unavailable_service_gives_the_usual_error(role_store, inv):
    inv.forward.side_effect = httpx.ConnectError("synthetic address")
    r = ask(headers_for("u", ["viewer"]))
    assert r.status_code == 502 and r.json() == {"detail": "downstream_unavailable"}

"""Feature 011 (T057): forecast parameter changes appear in the admin audit read, with the previous value, and nothing else."""

import pytest
from fastapi.testclient import TestClient
from mmi_common.auth import AuthError, Principal
from mmi_common.service import create_service_app

ROLES = {"buyer": {"viewer", "buyer"}, "admin": {"viewer", "buyer", "approver", "admin"}}


class V:
    def validate(self, token, required_roles=()):
        roles = ROLES.get(token, {"viewer"})
        if not set(required_roles) <= roles:
            raise AuthError("forbidden", 403)
        return Principal(f"user-{token}", frozenset(roles), None)


@pytest.fixture
def api(engine):
    from api import build_router, get_engine

    app = create_service_app("forecast-service", validator=V())
    app.include_router(build_router(app))
    app.dependency_overrides[get_engine] = lambda: engine
    return TestClient(app)


def h(role, **extra):
    return {"Authorization": f"Bearer {role}", **extra}


def test_the_audit_read_is_admin_only_and_shows_the_previous_value(api):
    api.put("/parameters/lead_time", json={"value": "9"}, headers=h("buyer"))
    api.put("/parameters/lead_time", json={"value": "12"}, headers=h("buyer", **{"If-Match": '"1"'}))
    assert api.get("/policy-audit", headers=h("buyer")).status_code == 403
    items = api.get("/policy-audit", headers=h("admin")).json()["items"]
    assert [i["action"] for i in items] == ["parameter.saved", "parameter.saved"]          # newest first
    newest, oldest = items
    assert oldest["before"] is None and oldest["after"]["value"] == "9"
    assert newest["before"]["value"] == "9" and newest["before"]["revision"] == 1 and newest["after"]["value"] == "12" and newest["entity_id"] == "lead_time"
    assert newest["actor"] == "user-buyer" and newest["outcome"] == "accepted"


def test_the_audit_says_how_many_changes_there_are_and_takes_up_to_5000(api):
    """Feature 023: the gateway counts the pages from ``total``, which ignores the row limit but follows the filters."""
    for i, value in enumerate(("9", "10", "11")):
        api.put("/parameters/lead_time", json={"value": value}, headers=h("buyer", **({"If-Match": f'"{i}"'} if i else {})))
    get = lambda qs: api.get(f"/policy-audit?{qs}", headers=h("admin"))                               # noqa: E731
    assert get("limit=1").json()["total"] == 3 and len(get("limit=1").json()["items"]) == 1
    assert get("limit=5000").status_code == 200 and get("limit=5001").status_code == 422
    for none in ("outcome=refused", "prefix=budget_cap.", "since=2999-01-01T00:00:00%2B00:00"):
        assert get(none).json() == {"items": [], "total": 0}


def test_the_audit_filters_run_before_the_row_limit(api):
    """T073: a prefix of another service, a refused outcome or a future start finds nothing; the right prefix finds the change."""
    api.put("/parameters/lead_time", json={"value": "9"}, headers=h("buyer"))
    assert len(api.get("/policy-audit?prefix=parameter.", headers=h("admin")).json()["items"]) == 1
    assert api.get("/policy-audit?prefix=budget_cap.", headers=h("admin")).json()["items"] == []
    assert api.get("/policy-audit?outcome=refused", headers=h("admin")).json()["items"] == []
    assert api.get("/policy-audit?since=2999-01-01T00:00:00%2B00:00", headers=h("admin")).json()["items"] == []

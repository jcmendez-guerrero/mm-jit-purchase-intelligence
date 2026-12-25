"""T008 (feature 022): the "Tienda" role (`shop`) is a known role, and a shop-only user reaches none of the office screens' routes."""

import re

import pytest
from auth.entra import identity_from_claims
from auth.session import COOKIE_NAME, create_session, sign_session
from db.roles import ROLES
from fastapi.testclient import TestClient
from main import app
from routes.rbac import VALID_ROLES

OPEN = re.compile(r"^/api/(auth/|me$|health|ready|special-orders|customers)")    # sign-in, own session, and the shop's own routes


def test_shop_is_a_known_role_everywhere():
    assert "shop" in ROLES and "shop" in VALID_ROLES
    assert identity_from_claims({"oid": "u-1", "roles": ["shop", "unknown"]})[2] == ["shop"]


def _office_get_routes():
    for path, ops in app.openapi()["paths"].items():           # the OpenAPI view lists every included router's routes
        if "get" in ops and path.startswith("/api/") and not OPEN.match(path):
            yield re.sub(r"\{[^}]+\}", "00000000-0000-4000-8000-000000000001", path)


@pytest.mark.parametrize("path", sorted(set(_office_get_routes())))
def test_a_shop_only_user_is_refused_every_office_read(path):
    sess = create_session("shop-1", "shop@example.com", ["shop"])
    res = TestClient(app).get(path, cookies={COOKIE_NAME: sign_session(sess)})
    assert res.status_code == 403, (path, res.status_code, res.text[:120])


def test_the_scan_covers_the_office_screens():
    paths = set(_office_get_routes())
    for screen in ("/api/proposals", "/api/costs", "/api/suppliers", "/api/dashboard", "/api/scenarios", "/api/imports", "/api/policies"):
        assert any(p.startswith(screen) for p in paths), screen

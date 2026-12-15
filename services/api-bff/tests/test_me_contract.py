"""Feature 021 (contracts/me-response.md): /api/me v2 names the user and gives effective and granted roles."""

import base64
import hashlib
import hmac
import json

from auth.session import get_secret_key, verify_session
from fastapi.testclient import TestClient
from main import app
from tests_support import headers_for


def test_me_gives_name_email_and_both_role_lists(role_store):
    res = TestClient(app).get("/api/me", headers=headers_for("admin-only", ["admin"]))
    body = res.json()
    assert res.status_code == 200 and body["email"] == "admin-only@example.invalid" and body["name"] == ""
    assert body["granted_roles"] == ["admin"] and set(body["roles"]) == {"admin", "approver", "buyer", "viewer"}


def test_dev_login_answers_with_the_same_shape(monkeypatch, role_store):
    monkeypatch.setenv("MMI_ENV", "dev")
    monkeypatch.setenv("MMI_ENABLE_DEV_LOGIN", "1")
    body = TestClient(app).post("/api/auth/dev-login", json={"user_id": "nobody", "email": "n@example.invalid"}).json()
    assert {"name", "email", "roles", "granted_roles", "csrf_token", "user_id"} <= body.keys() and body["granted_roles"] == ["viewer"]


def test_an_old_cookie_without_a_name_still_parses():
    payload = base64.urlsafe_b64encode(json.dumps({"user_id": "u", "email": "", "roles": ["viewer"], "mfa_auth_time": "2026-01-01T00:00:00+00:00",
                                                   "csrf_token": "c", "exp": 4102444800}).encode()).decode()
    sig = hmac.new(get_secret_key(), payload.encode(), hashlib.sha256).hexdigest()
    s = verify_session(f"{payload}.{sig}")
    assert s is not None and s.name == ""

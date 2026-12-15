"""Feature 021 (US1, ADR-025): outside dev the gateway signs the user token itself; a missing key fails readiness, not users."""

import logging
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from auth.identity import current_identity
from auth.session import create_session
from clients import base
from clients.base import get_downstream_token
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from mmi_common.auth import TokenValidator, key_id

AUD = "api://mmi-procurement-service"


def _key():
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return k, k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()


@pytest.fixture
def prod(monkeypatch):
    key, pem = _key()
    base._token_cache.clear()
    for name in ("MMI_DEV_ISSUER_URL", "MMI_TEST_SERVICE_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MMI_ENV", "prod")
    monkeypatch.setenv("MMI_USER_ISSUER", "mmi-api-bff")
    monkeypatch.setenv("MMI_BFF_SIGNING_KEY", pem)
    yield key
    base._token_cache.clear()


def _as_user(roles, mfa):
    return current_identity.set(create_session("admin-7", "a@example.invalid", roles, mfa_auth_time=mfa))


def test_the_gateway_signs_a_token_the_service_accepts(prod):
    mfa = datetime.now(UTC) - timedelta(minutes=3)
    ctx = _as_user(["admin"], mfa)
    try:
        token = get_downstream_token(AUD, ["admin"])
    finally:
        current_identity.reset(ctx)
    p = TokenValidator("mmi-api-bff", AUD, prod.public_key()).validate(token, ["approver"])
    assert p.subject == "admin-7" and p.granted_roles == {"admin"}                    # granted roles travel; the service expands them
    assert int(p.auth_time.timestamp()) == int(mfa.timestamp())
    assert jwt.get_unverified_header(token)["kid"] == key_id(prod.public_key())


def test_a_cached_token_always_has_a_minute_left(prod, monkeypatch):
    ctx = _as_user(["buyer"], datetime.now(UTC))
    try:
        first = get_downstream_token(AUD, ["buyer"])
        clock = base.time.monotonic()
        monkeypatch.setattr(base.time, "monotonic", lambda: clock + 239)             # just inside the cache window
        again = get_downstream_token(AUD, ["buyer"])
        monkeypatch.setattr(base.time, "monotonic", lambda: clock + 241)             # past it: a new token is signed
        later = get_downstream_token(AUD, ["buyer"])
    finally:
        current_identity.reset(ctx)
    exp = jwt.decode(first, options={"verify_signature": False})["exp"]
    iat = jwt.decode(first, options={"verify_signature": False})["iat"]
    assert again == first and exp - (iat + 239) >= 60
    assert later is not None


def test_the_dev_issuer_is_still_used_in_dev(monkeypatch):
    calls = []

    class Fake:
        def post(self, url, json):
            calls.append(json)

            class R:
                status_code = 200

                def json(self_inner):
                    return {"access_token": "dev-token"}

            return R()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    base._token_cache.clear()
    monkeypatch.delenv("MMI_TEST_SERVICE_TOKEN", raising=False)
    monkeypatch.setenv("MMI_ENV", "dev")
    monkeypatch.setenv("MMI_DEV_ISSUER_URL", "http://issuer.invalid")
    monkeypatch.setattr(base.httpx, "Client", lambda **kw: Fake())
    assert get_downstream_token(AUD, ["viewer"], subject="svc-x") == "dev-token" and calls
    base._token_cache.clear()


@pytest.mark.parametrize("pem", [None, "not a key"])
def test_without_a_usable_key_the_call_fails_with_an_identity_error_and_a_clear_log(monkeypatch, pem):
    base._token_cache.clear()
    for name in ("MMI_DEV_ISSUER_URL", "MMI_TEST_SERVICE_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MMI_ENV", "prod")
    if pem is None:
        monkeypatch.delenv("MMI_BFF_SIGNING_KEY", raising=False)
    else:
        monkeypatch.setenv("MMI_BFF_SIGNING_KEY", pem)
    seen: list[str] = []
    handler = logging.Handler()
    handler.emit = lambda record: seen.append(record.getMessage())  # type: ignore[method-assign]
    logging.getLogger("mmi.api_bff.clients").addHandler(handler)
    try:
        with pytest.raises(RuntimeError) as exc:
            get_downstream_token(AUD, ["viewer"], subject="svc-x")
    finally:
        logging.getLogger("mmi.api_bff.clients").removeHandler(handler)
    assert "identity" in str(exc.value)                                               # main.py maps it to 503 authentication_unavailable
    text = " ".join(seen)
    assert "MMI_BFF_SIGNING_KEY" in text and "not a key" not in text and "BEGIN" not in text


@pytest.mark.parametrize(("pem", "status"), [(None, 503), ("not a key", 503), ("valid", 200)])
def test_readiness_needs_the_signing_key_outside_dev(monkeypatch, pem, status):
    from main import app

    for name in ("MMI_DEV_ISSUER_URL", "MMI_TEST_SERVICE_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MMI_ENV", "prod")
    monkeypatch.setenv("MMI_USER_ISSUER", "mmi-api-bff")
    if pem is None:
        monkeypatch.delenv("MMI_BFF_SIGNING_KEY", raising=False)
    else:
        monkeypatch.setenv("MMI_BFF_SIGNING_KEY", _key()[1] if pem == "valid" else pem)
    assert TestClient(app).get("/readyz").status_code == status

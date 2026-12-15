"""Feature 021 (US1): procurement accepts the gateway's user token and acts as the token's user."""

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends
from fastapi.testclient import TestClient
from mmi_common.auth import Principal, TokenSigner
from mmi_common.service import create_service_app


def test_a_gateway_signed_token_is_accepted_and_names_the_user(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    for name in ("MMI_DEV_ISSUER_URL", "MMI_JWKS_URL", "MMI_USER_ISSUER_PUBLIC_KEY_PREV"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("MMI_ENV", "prod")
    monkeypatch.setenv("MMI_USER_ISSUER", "mmi-api-bff")
    monkeypatch.setenv("MMI_USER_ISSUER_PUBLIC_KEY", pub)
    app = create_service_app("procurement-service")

    @app.get("/probe")
    def probe(p: Principal = Depends(app.state.require_roles("buyer"))) -> dict:
        return {"subject": p.subject, "granted": sorted(p.granted_roles)}

    token = TokenSigner("mmi-api-bff", key).issue("admin-7", "api://mmi-procurement-service", ["admin"])
    res = TestClient(app).get("/probe", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200 and res.json() == {"subject": "admin-7", "granted": ["admin"]}
    assert TestClient(app).get("/readyz").status_code == 200

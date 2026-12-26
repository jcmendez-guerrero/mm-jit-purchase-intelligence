"""Feature 021 (ADR-025, dto/user_token.v1): tokens the gateway signs for services, and services trusting a second issuer."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from mmi_common.auth import AuthError, DevIssuer, TokenSigner, TokenValidator
from mmi_common.service import validator_from_env
from mmi_models.dto.user_token_v1_schema import UserToken

AUD = "api://mmi-demo"
ISS = "mmi-api-bff"


def _pems():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    pub = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return priv, pub


@pytest.fixture
def keys():
    return _pems()


@pytest.fixture
def user_issuer_env(monkeypatch, keys):
    monkeypatch.delenv("MMI_DEV_ISSUER_URL", raising=False)
    monkeypatch.delenv("MMI_JWKS_URL", raising=False)
    monkeypatch.delenv("MMI_USER_ISSUER_PUBLIC_KEY_PREV", raising=False)
    monkeypatch.setenv("MMI_ENV", "prod")
    monkeypatch.setenv("MMI_USER_ISSUER", ISS)
    monkeypatch.setenv("MMI_USER_ISSUER_PUBLIC_KEY", keys[1])
    return keys


def test_signed_token_has_the_contract_claims_and_a_kid(keys):
    mfa = datetime(2026, 12, 15, 8, 0, tzinfo=UTC)
    token = TokenSigner(ISS, keys[0]).issue("u-1", AUD, ["admin"], auth_time=mfa)
    header = jwt.get_unverified_header(token)
    claims = jwt.decode(token, options={"verify_signature": False})
    assert header["alg"] == "RS256" and header["kid"]
    assert claims["exp"] - claims["iat"] == 300
    assert claims["auth_time"] == int(mfa.timestamp())
    UserToken.model_validate(claims)                      # exactly the contract: no e-mail, name or other claim


def test_unknown_second_factor_time_is_zero_never_now(keys):
    claims = jwt.decode(TokenSigner(ISS, keys[0]).issue("u-1", AUD, ["viewer"]), options={"verify_signature": False})
    assert claims["auth_time"] == 0


def test_a_service_accepts_the_gateway_token(user_issuer_env):
    token = TokenSigner(ISS, user_issuer_env[0]).issue("u-1", AUD, ["buyer"])
    p = validator_from_env(AUD).validate(token, ["buyer"])
    assert p.subject == "u-1" and p.granted_roles == {"buyer"}


@pytest.mark.parametrize("problem", ["audience", "expired", "tampered", "unknown_kid"])
def test_bad_gateway_tokens_are_refused(user_issuer_env, problem):
    priv = user_issuer_env[0]
    signer = TokenSigner(ISS, priv)
    if problem == "audience":
        token = signer.issue("u-1", "api://other", ["buyer"])
    elif problem == "expired":
        token = signer.issue("u-1", AUD, ["buyer"], now=datetime.now(UTC) - timedelta(minutes=10))
    elif problem == "tampered":
        head, body, sig = signer.issue("u-1", AUD, ["buyer"]).split(".")
        token = f"{head}.{body}.{sig[:-4]}AAAA"
    else:
        token = TokenSigner(ISS, _pems()[0]).issue("u-1", AUD, ["buyer"])
    with pytest.raises(AuthError) as exc:
        validator_from_env(AUD).validate(token)
    assert exc.value.status == 401


def test_the_previous_key_is_accepted_during_rotation(user_issuer_env, monkeypatch):
    old_priv, old_pub = _pems()
    monkeypatch.setenv("MMI_USER_ISSUER_PUBLIC_KEY_PREV", old_pub)
    token = TokenSigner(ISS, old_priv).issue("u-1", AUD, ["viewer"])
    assert validator_from_env(AUD).validate(token).subject == "u-1"


def test_the_other_issuer_is_still_trusted_next_to_the_gateway(user_issuer_env, monkeypatch):
    dev = DevIssuer()
    monkeypatch.setenv("MMI_ENV", "dev")
    monkeypatch.setenv("MMI_DEV_ISSUER_URL", "http://dev-issuer.local")
    monkeypatch.setattr("mmi_common.service._fetch_public_key", lambda _url: dev.public_pem)
    v = validator_from_env(AUD)
    assert v.validate(dev.issue("svc-forecast", AUD, ["viewer"])).subject == "svc-forecast"
    assert v.validate(TokenSigner(ISS, user_issuer_env[0]).issue("u-1", AUD, ["viewer"])).subject == "u-1"


def test_a_plain_validator_still_works_without_the_second_issuer():
    dev = DevIssuer()
    v = TokenValidator(dev.issuer, AUD, dev.public_key)
    assert v.validate(dev.issue("u", AUD)).subject == "u"


@pytest.fixture
def entra_env(user_issuer_env, monkeypatch):
    """The identity provider's side: its issuer, its key set and a token maker."""
    priv, pub = _pems()
    monkeypatch.setenv("MMI_ISSUER", "https://idp.example.invalid/v2.0")
    monkeypatch.setenv("MMI_JWKS_URL", "https://idp.example.invalid/keys")
    monkeypatch.setattr(jwt, "PyJWKClient", lambda url: type("Keys", (), {"get_signing_key_from_jwt": lambda self, token: type("Key", (), {"key": pub})})())

    def token(aud):
        now = datetime.now(UTC)
        return jwt.encode({"iss": "https://idp.example.invalid/v2.0", "sub": "svc", "aud": aud, "iat": now, "exp": now + timedelta(minutes=5), "roles": ["viewer"]}, priv, algorithm="RS256", headers={"kid": "k"})

    return user_issuer_env[0], token


def test_each_issuer_has_its_own_audience(entra_env, monkeypatch):
    """ADR-027: identity-provider tokens carry the API's client id; the gateway's keep ``api://mmi-<service>``."""
    gateway_key, entra = entra_env
    monkeypatch.setenv("MMI_ENTRA_AUDIENCE", "synthetic-client-id")
    v = validator_from_env(AUD)
    assert v.validate(entra("synthetic-client-id"), ["viewer"]).subject == "svc"
    assert v.validate(TokenSigner(ISS, gateway_key).issue("u-1", AUD, ["viewer"]), ["viewer"]).subject == "u-1"
    for wrong in (entra(AUD), TokenSigner(ISS, gateway_key).issue("u-1", "synthetic-client-id", ["viewer"])):
        with pytest.raises(AuthError):
            v.validate(wrong, ["viewer"])


@pytest.mark.parametrize("unset", [None, ""])
def test_without_the_setting_both_issuers_share_the_audience(entra_env, monkeypatch, unset):
    monkeypatch.delenv("MMI_ENTRA_AUDIENCE", raising=False)
    if unset is not None:
        monkeypatch.setenv("MMI_ENTRA_AUDIENCE", unset)
    assert validator_from_env(AUD).validate(entra_env[1](AUD), ["viewer"]).subject == "svc"

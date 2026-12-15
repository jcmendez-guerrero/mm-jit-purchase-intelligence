"""Service-to-service and user token validation (managed-identity / Entra tokens, dev issuer).

Tokens are JWTs. In Azure the keys come from the issuer's JWKS; locally a dev issuer signs with
an RSA key generated at start-up. Validation always checks signature, issuer, audience, expiry
and (for services) required app roles.
"""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


class AuthError(Exception):
    def __init__(self, message: str, status: int = 401):
        super().__init__(message)
        self.status = status


# Feature 021: an administrator may do everything an approver, a buyer and a viewer may. Separation of duties compares people, not roles.
ROLE_INCLUSION: dict[str, frozenset[str]] = {"admin": frozenset({"approver", "buyer", "viewer"})}


def effective_roles(granted: Iterable[str]) -> frozenset[str]:
    """The granted roles plus the ones they include. Other names (a service identity's role) are kept as they are."""
    held = frozenset(granted)
    return held.union(*(ROLE_INCLUSION.get(r, frozenset()) for r in held))


@dataclass(frozen=True)
class Principal:
    subject: str
    roles: frozenset[str]                  # effective roles: what checks use
    auth_time: datetime | None
    claims: dict[str, Any] = field(default_factory=dict, compare=False)
    granted_roles: frozenset[str] = field(init=False, compare=False)    # as held: what audit records

    def __post_init__(self) -> None:
        held = frozenset(self.roles)
        object.__setattr__(self, "granted_roles", held)
        object.__setattr__(self, "roles", effective_roles(held))

    def mfa_fresh(self, max_age: timedelta = timedelta(minutes=5), now: datetime | None = None) -> bool:
        if self.auth_time is None:
            return False
        return ((now or datetime.now(UTC)) - self.auth_time) <= max_age


class TokenValidator:
    def __init__(self, issuer: str, audience: str, key: Any, algorithms: Iterable[str] = ("RS256",)):
        self._issuer, self._audience, self._key = issuer, audience, key
        self._algs = list(algorithms)

    def validate(self, token: str, required_roles: Iterable[str] = ()) -> Principal:
        try:
            claims = jwt.decode(
                token, self._key, algorithms=self._algs, audience=self._audience, issuer=self._issuer,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except jwt.PyJWTError as exc:
            raise AuthError(f"invalid token: {exc.__class__.__name__}") from exc
        auth_time = claims.get("auth_time")
        principal = Principal(
            subject=claims["sub"], roles=frozenset(claims.get("roles", [])),
            auth_time=datetime.fromtimestamp(auth_time, UTC) if auth_time else None, claims=claims,
        )
        if set(required_roles) - principal.roles:
            raise AuthError("missing required role", status=403)
        return principal


def key_id(public_key: Any) -> str:
    """The `kid` of a public key: base64url SHA-256 of its DER SubjectPublicKeyInfo, without padding."""
    der = public_key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return base64.urlsafe_b64encode(hashlib.sha256(der).digest()).rstrip(b"=").decode()


def load_public_key(pem: str) -> Any:
    """A PEM public key from configuration (a literal `\\n` is accepted for line breaks); ValueError when unusable."""
    return serialization.load_pem_public_key(pem.replace("\\n", "\n").encode())


class TokenSigner:
    """Signs the user tokens of dto/user_token.v1 (ADR-025). The gateway holds the only private key."""

    TTL = timedelta(seconds=300)

    def __init__(self, issuer: str, private_key: Any):
        if isinstance(private_key, (str, bytes)):
            pem = private_key.encode() if isinstance(private_key, str) else private_key
            private_key = serialization.load_pem_private_key(pem.replace(b"\\n", b"\n"), password=None)
        self.issuer = issuer
        self._private = private_key
        self.kid = key_id(private_key.public_key())

    @property
    def public_key(self) -> Any:
        return self._private.public_key()

    def issue(
        self, subject: str, audience: str, roles: Iterable[str] = (), auth_time: datetime | None = None,
        ttl: timedelta | None = None, now: datetime | None = None,
    ) -> str:
        now = now or datetime.now(UTC)
        claims: dict[str, Any] = {
            "iss": self.issuer, "aud": audience, "sub": subject, "roles": sorted(set(roles)),
            "iat": int(now.timestamp()), "exp": int((now + (ttl or self.TTL)).timestamp()),
            "auth_time": int(auth_time.timestamp()) if auth_time else 0,          # unknown is 0, never "now"
        }
        return jwt.encode(claims, self._private, algorithm="RS256", headers={"kid": self.kid})


class IssuerRouter:
    """Trusts the gateway's user tokens (keys by `kid`) next to one other validator (Entra or dev issuer), chosen by `iss`."""

    def __init__(self, user_issuer: str, audience: str, user_keys: list[Any], other: TokenValidator | None):
        self._user_issuer = user_issuer
        self._by_kid = {key_id(k): TokenValidator(user_issuer, audience, k) for k in user_keys}
        self._other = other

    def validate(self, token: str, required_roles: Iterable[str] = ()) -> Principal:
        try:
            iss = jwt.decode(token, options={"verify_signature": False}).get("iss")
            kid = jwt.get_unverified_header(token).get("kid")
        except jwt.PyJWTError as exc:
            raise AuthError(f"invalid token: {exc.__class__.__name__}") from exc
        if iss == self._user_issuer:
            validator = self._by_kid.get(str(kid))
            if validator is None:
                raise AuthError("invalid token: unknown key")
            return validator.validate(token, required_roles)
        if self._other is None:
            raise AuthError("invalid token: untrusted issuer")
        return self._other.validate(token, required_roles)


class DevIssuer:
    """Local-only token issuer for tests and Compose. Never deployed."""

    def __init__(self, issuer: str = "http://dev-issuer.local"):
        self.issuer = issuer
        self._signer = TokenSigner(issuer, rsa.generate_private_key(public_exponent=65537, key_size=2048))

    @property
    def public_key(self) -> Any:
        return self._signer.public_key

    @property
    def public_pem(self) -> str:
        return str(self.public_key.public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        ).decode())

    def issue(
        self, subject: str, audience: str, roles: Iterable[str] = (), ttl: timedelta = timedelta(minutes=30),
        auth_time: datetime | None = None, now: datetime | None = None,
    ) -> str:
        now = now or datetime.now(UTC)
        return self._signer.issue(subject, audience, roles, auth_time=auth_time or now, ttl=ttl, now=now)   # dev keeps "second factor now" by default


def bearer_token(authorization_header: str | None) -> str:
    if not authorization_header or not authorization_header.lower().startswith("bearer "):
        raise AuthError("missing bearer token")
    return authorization_header.split(" ", 1)[1].strip()

"""Base HTTP client for BFF downstream service communication."""

from __future__ import annotations

import logging
import os
import time
from datetime import datetime
from typing import Any

import httpx
from auth.identity import current_identity
from mmi_common.auth import TokenSigner

logger = logging.getLogger("mmi.api_bff.clients")

# In-memory cache for service tokens: {cache_key: (token, expiry_timestamp)}
_token_cache: dict[str, tuple[str, float]] = {}
CACHE_SECONDS = 240          # signed tokens live 300 s: a cached one always has a minute left when sent (feature 021)
_signer_cache: dict[str, TokenSigner] = {}


def signer() -> TokenSigner:
    """The gateway's user-token signer from MMI_BFF_SIGNING_KEY (ADR-025). RuntimeError naming the setting, never the key."""
    pem = os.environ.get("MMI_BFF_SIGNING_KEY", "").strip()
    issuer = os.environ.get("MMI_USER_ISSUER", "mmi-api-bff")
    if not pem:
        logger.warning("identity signer unavailable: MMI_BFF_SIGNING_KEY is missing")
        raise RuntimeError("identity signer unavailable")
    hit = _signer_cache.get(f"{issuer}|{pem}")
    if hit is None:
        try:
            hit = TokenSigner(issuer, pem)
        except (ValueError, TypeError) as exc:
            logger.warning("identity signer unavailable: MMI_BFF_SIGNING_KEY is not a usable private key")
            raise RuntimeError("identity signer unavailable") from exc
        _signer_cache.clear()
        _signer_cache[f"{issuer}|{pem}"] = hit
    return hit


def signer_ready() -> bool:
    """Readiness (FR-004): outside dev the gateway must be able to sign."""
    if os.environ.get("MMI_ENV") == "dev" or os.environ.get("MMI_DEV_ISSUER_URL"):
        return True
    try:
        signer()
    except RuntimeError:
        return False
    return True


def get_downstream_token(audience: str, roles: list[str] | None = None, subject: str | None = None, auth_time: datetime | None = None) -> str:
    """Obtain a Bearer token for a downstream service.

    On behalf of the authenticated user when there is one (subject = user id, the user's effective roles only, the user's real
    second-factor time); otherwise as the BFF service identity with exactly the roles asked for. Locally the dev issuer signs
    it; in Azure the same shape comes from the identity provider's on-behalf-of flow. There is no fabricated fallback token.
    """
    if explicit_token := os.environ.get("MMI_TEST_SERVICE_TOKEN"):
        return explicit_token

    identity = current_identity.get()
    on_behalf_of = subject is None and identity is not None
    if on_behalf_of and identity is not None:
        subject, auth_time = identity.user_id, identity.mfa_datetime
    subject = subject or "svc-api-bff"
    roles_list = sorted(set(roles)) if roles else (["viewer"] if on_behalf_of else [])
    auth_epoch = int(auth_time.timestamp()) if auth_time else None
    cache_key = f"{audience}|{subject}|{','.join(roles_list)}|{auth_epoch}"
    now = time.monotonic()

    cached = _token_cache.get(cache_key)
    if cached and cached[1] > now:
        return cached[0]

    dev_issuer = os.environ.get("MMI_DEV_ISSUER_URL")
    if not dev_issuer:                                         # every deployed environment: the gateway signs (ADR-025)
        token = signer().issue(subject, audience, roles_list, auth_time=auth_time)
        _token_cache[cache_key] = (token, now + CACHE_SECONDS)
        return token
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(f"{dev_issuer.rstrip('/')}/token", json={
                "subject": subject, "audience": audience, "roles": roles_list, "user": on_behalf_of, "auth_time": auth_epoch})
    except Exception as exc:
        raise RuntimeError("identity issuer unreachable") from exc
    if resp.status_code != 200:
        logger.warning("identity issuer refused the token request: status %s", resp.status_code)
        raise RuntimeError("identity issuer refused the token request")
    token = resp.json()["access_token"]
    _token_cache[cache_key] = (token, now + CACHE_SECONDS)     # short, because a user's roles and second factor can change
    return str(token)


def downstream_timeout() -> float:
    """Seconds to wait for a service; long enough for a scale-from-zero start (MMI_DOWNSTREAM_TIMEOUT_S, default 30)."""
    return float(os.environ.get("MMI_DOWNSTREAM_TIMEOUT_S", "30"))


async def _read_with_one_retry(base_url: str, method: str, path: str, **kw: Any) -> httpx.Response:
    """A read may retry one connect timeout (a cold start); a write never is retried."""
    for attempt in (1, 2):
        try:
            async with httpx.AsyncClient(base_url=base_url, timeout=downstream_timeout()) as client:
                return await client.request(method, path, **kw)
        except httpx.ConnectTimeout:
            if attempt == 2:
                raise
    raise AssertionError("unreachable")


class DownstreamClient:
    def __init__(self, base_url: str, audience: str):
        self.base_url = base_url.rstrip("/")
        self.audience = audience

    def _headers(self, user_id: str | None = None, roles: list[str] | None = None) -> dict[str, str]:
        token = get_downstream_token(self.audience, roles)
        identity = current_identity.get()
        return {
            "Authorization": f"Bearer {token}",
            "X-User-ID": identity.user_id if identity else (user_id or "bff"),     # informational; the token is what services trust
        }

    async def get(self, path: str, params: dict[str, Any] | None = None, user_id: str | None = None, roles: list[str] | None = None) -> httpx.Response:
        return await _read_with_one_retry(self.base_url, "GET", path, params=params, headers=self._headers(user_id, roles))

    async def post(self, path: str, json: Any = None, user_id: str | None = None, roles: list[str] | None = None,
                   extra_headers: dict[str, str] | None = None) -> httpx.Response:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=downstream_timeout()) as client:
            return await client.post(path, json=json, headers={**self._headers(user_id, roles), **(extra_headers or {})})

    async def put(self, path: str, json: Any = None, user_id: str | None = None, roles: list[str] | None = None,
                  extra_headers: dict[str, str] | None = None) -> httpx.Response:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=downstream_timeout()) as client:
            return await client.put(path, json=json, headers={**self._headers(user_id, roles), **(extra_headers or {})})

    async def patch(self, path: str, json: Any = None, user_id: str | None = None, roles: list[str] | None = None,
                    extra_headers: dict[str, str] | None = None, params: dict[str, Any] | None = None) -> httpx.Response:
        async with httpx.AsyncClient(base_url=self.base_url, timeout=downstream_timeout()) as client:
            return await client.patch(path, json=json, params=params, headers={**self._headers(user_id, roles), **(extra_headers or {})})

    async def forward(self, method: str, path: str, *, json: Any = None, params: dict[str, Any] | None = None, user_id: str | None = None,
                      roles: list[str] | None = None, if_match: str | None = None, extra_headers: dict[str, str] | None = None) -> Any:
        """Calls the downstream service as the signed-in user and returns its JSON; a refusal raises HTTPStatusError (turned into a stable code by main)."""
        headers = {**self._headers(user_id, roles), **({"If-Match": if_match} if if_match else {}), **(extra_headers or {})}
        if method.upper() == "GET":
            res = await _read_with_one_retry(self.base_url, "GET", path, json=json, params=params, headers=headers)
        else:
            async with httpx.AsyncClient(base_url=self.base_url, timeout=downstream_timeout()) as client:
                res = await client.request(method, path, json=json, params=params, headers=headers)
        res.raise_for_status()
        return res.json() if res.content else {}

    async def forward_raw(self, method: str, path: str, *, params: dict[str, Any] | None = None, files: Any = None, data: Any = None, json_body: Any = None,
                          user_id: str | None = None, roles: list[str] | None = None, timeout: float = 60.0) -> httpx.Response:
        """Like ``forward`` but returns the response untouched (downloads, multipart uploads); a refusal still raises."""
        async with httpx.AsyncClient(base_url=self.base_url, timeout=timeout) as client:
            res = await client.request(method, path, params=params, files=files, data=data, json=json_body, headers=self._headers(user_id, roles))
        res.raise_for_status()
        return res

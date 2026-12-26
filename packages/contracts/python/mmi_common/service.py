"""FastAPI service skeleton: health endpoints and an authentication/role dependency.

Key material comes from the environment:
- ``MMI_DEV_ISSUER_URL``: local dev issuer (Compose only, ``MMI_ENV=dev``) serving ``/public-key``;
- ``MMI_JWKS_URL``: the identity provider's JWKS in Azure (managed identities / Entra ID);
- ``MMI_USER_ISSUER`` with ``MMI_USER_ISSUER_PUBLIC_KEY`` (and, while rotating, ``MMI_USER_ISSUER_PUBLIC_KEY_PREV``):
  the gateway's user tokens (ADR-025), trusted next to the issuer above.
Audience defaults to ``api://mmi-<service>``; the issuer to ``MMI_ISSUER``. ``MMI_ENTRA_AUDIENCE`` is the audience of the identity
provider's tokens only: in version 2 tokens it is the client id of the service's API registration (ADR-027).
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import unquote_to_bytes

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from .auth import AuthError, IssuerRouter, Principal, TokenValidator, bearer_token, load_public_key
from .logging import configure_logging
from .time import set_correlation_id

# A JSON escape of U+0000 (an odd number of backslashes before u0000; an escaped backslash followed by the text u0000 is not one).
_NUL_ESCAPE = re.compile(rb"(?<!\\)(?:\\\\)*\\u0000")
MAX_INSPECTED_BODY = 1024 * 1024        # a JSON body declared larger than this is not read by the NUL guard (the biggest service limit today is 256 KiB, procurement FR-040)


def _refused() -> JSONResponse:
    return JSONResponse({"detail": "invalid_input"}, status_code=422)


def reject_nul(*values: str | None) -> None:
    """422 ``invalid_input`` when a text value that is about to be stored or looked up holds a NUL byte (PostgreSQL cannot store U+0000).

    The guard in ``create_service_app`` cannot read a multipart body (the file bytes share it), so a route that takes a multipart text field calls this.
    """
    if any(v and "\x00" in v for v in values):
        raise HTTPException(status_code=422, detail="invalid_input")


def _fetch_public_key(url: str) -> str:
    """Fetch the PEM public key from dev-issuer, handling both plain-text and JSON responses."""
    resp = httpx.get(f"{url}/public-key", timeout=5)
    resp.raise_for_status()
    content_type = resp.headers.get("content-type", "")
    if "application/json" in content_type:
        # FastAPI may JSON-encode the PEM string; unwrap it.
        return resp.json()
    pem = resp.text
    # Guard against leftover JSON quotes (older images).
    if pem.startswith('"') and pem.endswith('"'):
        import json
        pem = json.loads(pem)
    return pem


logger = logging.getLogger("mmi.auth")


def user_issuer_keys() -> list[Any]:
    """The gateway's public key(s) when ``MMI_USER_ISSUER`` is set; RuntimeError naming the setting when none is usable."""
    keys = []
    for name in ("MMI_USER_ISSUER_PUBLIC_KEY", "MMI_USER_ISSUER_PUBLIC_KEY_PREV"):
        if pem := os.environ.get(name, "").strip():
            try:
                keys.append(load_public_key(pem))
            except ValueError as exc:
                raise RuntimeError(f"{name} is not a usable public key") from exc
    if not keys:
        raise RuntimeError("MMI_USER_ISSUER_PUBLIC_KEY is missing")
    return keys


def user_issuer_ready() -> bool:
    """Readiness (FR-004): outside dev, a service told to trust the gateway issuer needs a usable key."""
    if os.environ.get("MMI_ENV") == "dev" or not os.environ.get("MMI_USER_ISSUER"):
        return True
    try:
        user_issuer_keys()
    except RuntimeError as exc:
        logger.warning("not ready: %s", exc)          # names the setting, never the key
        return False
    return True


def validator_from_env(audience: str) -> TokenValidator | IssuerRouter:
    other = _other_validator(audience)
    if user_issuer := os.environ.get("MMI_USER_ISSUER"):
        return IssuerRouter(user_issuer, audience, user_issuer_keys(), other)
    if other is None:
        raise RuntimeError("configure MMI_DEV_ISSUER_URL (dev) or MMI_JWKS_URL")
    return other


def _other_validator(audience: str) -> TokenValidator | None:
    issuer = os.environ.get("MMI_ISSUER", "http://dev-issuer.local")
    if url := os.environ.get("MMI_DEV_ISSUER_URL"):
        if os.environ.get("MMI_ENV") != "dev":
            raise RuntimeError("the dev issuer is only allowed with MMI_ENV=dev")
        pem = _fetch_public_key(url)
        return TokenValidator(issuer, audience, pem)
    if jwks := os.environ.get("MMI_JWKS_URL"):
        import jwt

        client = jwt.PyJWKClient(jwks)

        class _Jwks(TokenValidator):
            def validate(self, token: str, required_roles: Any = ()) -> Principal:
                self._key = client.get_signing_key_from_jwt(token).key
                return super().validate(token, required_roles)

        return _Jwks(issuer, os.environ.get("MMI_ENTRA_AUDIENCE") or audience, None)
    return None


def create_service_app(
    name: str,
    validator: TokenValidator | Callable[[], TokenValidator] | None = None,
    readiness: list[Callable[[], bool]] | None = None,
    user_issuer_check: bool = True,
) -> FastAPI:
    configure_logging()
    app = FastAPI(title=name)
    audience = os.environ.get("MMI_AUDIENCE", f"api://mmi-{name}")
    holder: dict[str, TokenValidator | IssuerRouter] = {}
    readiness = [*(readiness or []), *([user_issuer_ready] if user_issuer_check else [])]   # the gateway signs; it checks its own key

    def get_validator() -> TokenValidator | IssuerRouter:
        if "v" not in holder:
            v = validator() if callable(validator) else validator
            holder["v"] = v or validator_from_env(audience)
        return holder["v"]

    def require_roles(*roles: str) -> Callable[..., Principal]:
        def dep(authorization: str | None = Header(default=None), x_correlation_id: str | None = Header(default=None)) -> Principal:
            set_correlation_id(x_correlation_id)
            try:
                token = bearer_token(authorization)  # reject anonymous calls before any key lookup
                return get_validator().validate(token, roles)
            except AuthError as exc:
                raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
            except RuntimeError as exc:  # identity configuration missing: fail closed
                raise HTTPException(status_code=503, detail="authentication not configured") from exc

        return dep

    app.state.require_roles = require_roles

    @app.middleware("http")
    async def refuse_nul_bytes(request: Request, call_next: Callable[..., Any]) -> Any:
        """PostgreSQL cannot store a NUL byte: an id or key carrying one would reach the database and come back as a server error (feature 011, T081, T082, T091)."""
        if "\x00" in request.scope["path"] or b"\x00" in unquote_to_bytes(request.scope.get("query_string", b"")):
            return _refused()
        media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        declared = request.headers.get("content-length", "")
        too_large = declared.isdigit() and int(declared) > MAX_INSPECTED_BODY             # not held in memory here: the route or the service's own size limit deals with it
        is_form = media_type == "application/x-www-form-urlencoded"
        # JSON and url-encoded forms are text that gets stored; multipart and uploads carry file bytes, so the routes that store a multipart text field call reject_nul.
        if (media_type == "application/json" or media_type.endswith("+json") or is_form) and not too_large:
            if declared.isdigit():
                body = await request.body()
            else:                                                                         # no length declared (chunked): stop reading at the cap instead of holding it all
                chunks: list[bytes] = []
                size = 0
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_INSPECTED_BODY:
                        return JSONResponse({"detail": "payload_too_large"}, status_code=413)
                    chunks.append(chunk)
                body = request._body = b"".join(chunks)                                   # replayed to the route
            if b"\x00" in body or (b"%00" in body if is_form else _NUL_ESCAPE.search(body)):
                return _refused()
        return await call_next(request)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "service": name}

    @app.get("/readyz")
    def readyz() -> dict[str, str]:
        if not all(check() for check in readiness):
            raise HTTPException(status_code=503, detail="not ready")
        return {"status": "ready", "service": name}

    @app.get("/whoami")
    def whoami(principal: Principal = Depends(require_roles())) -> dict[str, Any]:
        return {"subject": principal.subject, "roles": sorted(principal.roles)}

    return app

"""Closed allowlist for contact requests (feature 022). Separate from the cost allowlist in writer/allowlist.py, which is unchanged.

The real Siweb paths are a Gate 0 item (T040). Until they are recorded in siweb-allowlist.md and copied into CONFIRMED, every contact
request is refused before it is built. PROVISIONAL matches the synthetic mock only and is never used by the service itself.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit


@dataclass(frozen=True)
class ContactPaths:
    search: str | None          # GET, the text goes in the query string `q`
    detail: str | None          # GET, `{ref}` is the contact reference
    create: str | None          # POST, one contact


CONFIRMED = ContactPaths(None, None, None)                    # TBD in Gate 0: nothing is allowed
PROVISIONAL = ContactPaths("/api/public/contacts", "/api/public/contacts/{ref}", "/api/public/contacts")   # synthetic mock only
REF = r"[0-9]{1,12}"


class ContactRefused(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class ContactAllowlist:
    host: str
    paths: ContactPaths = CONFIRMED
    allow_http: bool = False
    refusals: list[str] = field(default_factory=list)

    def check(self, op: str, method: str, url: str) -> None:
        try:
            self._check(op, method.upper(), url)
        except ContactRefused as exc:
            self.refusals.append(exc.reason)
            raise

    def _check(self, op: str, method: str, url: str) -> None:
        template = {"search": self.paths.search, "detail": self.paths.detail, "create": self.paths.create}.get(op)
        if template is None:
            raise ContactRefused("path_tbd")
        if method != ("POST" if op == "create" else "GET"):
            raise ContactRefused("method_not_allowed")
        p = urlsplit(url)
        if p.scheme != "https" and not (self.allow_http and p.scheme == "http"):
            raise ContactRefused("scheme_not_allowed")
        if p.username or p.password or "@" in p.netloc or (p.hostname or "").lower() != self.host.lower():
            raise ContactRefused("host_not_allowed")
        if unquote(p.path) != p.path or ".." in p.path or "//" in p.path:
            raise ContactRefused("path_not_normalised")
        if not re.fullmatch(re.escape(template).replace(re.escape("{ref}"), REF), p.path):
            raise ContactRefused("path_not_allowed")
        if op != "search" and p.query:
            raise ContactRefused("query_not_allowed")

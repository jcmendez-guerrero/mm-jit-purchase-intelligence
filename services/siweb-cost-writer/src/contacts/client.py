"""Siweb contact client: allowlist first, one bounded request, no redirects, bodies never logged. Only customers are returned."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urljoin

import httpx
from writer.client import PermanentError, TokenProvider, TransientError

from contacts.allowlist import ContactAllowlist


@dataclass(frozen=True)
class Contact:
    ref: int
    name: str
    phone: str | None
    email: str | None


def _contact(row: dict[str, Any]) -> Contact | None:
    """shortcut: the customer/supplier marker and field names follow the provisional mock; Gate 0 (T040) fixes the real ones."""
    if row.get("type") != "customer" or not isinstance(row.get("id"), int) or not row.get("name"):
        return None
    return Contact(int(row["id"]), str(row["name"])[:120], row.get("phone") or None, row.get("email") or None)


@dataclass
class ContactsClient:
    http: httpx.Client
    base_url: str
    allowlist: ContactAllowlist
    tokens: TokenProvider

    def _send(self, op: str, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        url = urljoin(self.base_url, path)
        self.allowlist.check(op, method, url)
        try:
            resp = self.http.request(method, url, json=body, follow_redirects=False,
                                     headers={"Authorization": f"Bearer {self.tokens.get_token()}", "Accept": "application/json"})
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise TransientError(type(exc).__name__) from exc
        if resp.status_code in (408, 429) or resp.status_code >= 500:
            raise TransientError(f"HTTP {resp.status_code}")
        if resp.status_code == 404 and op == "detail":
            return None
        if resp.status_code >= 300:
            raise PermanentError(f"HTTP {resp.status_code}", resp.status_code)
        try:
            return resp.json().get("data")
        except ValueError as exc:
            raise PermanentError("response is not JSON", resp.status_code) from exc

    def search(self, q: str) -> list[Contact]:
        rows = self._send("search", "GET", f"{self.allowlist.paths.search}?{urlencode({'q': q})}") or []
        return [c for c in (_contact(r) for r in rows if isinstance(r, dict)) if c]

    def detail(self, ref: int) -> Contact | None:
        row = self._send("detail", "GET", str(self.allowlist.paths.detail).replace("{ref}", str(int(ref))))
        return _contact(row) if isinstance(row, dict) else None

    def create(self, name: str, phone: str | None, email: str | None) -> Contact:
        body = {"name": name, "type": "customer", **({"phone": phone} if phone else {}), **({"email": email} if email else {})}
        c = _contact(self._send("create", "POST", str(self.allowlist.paths.create), body) or {})
        if c is None:
            raise PermanentError("unexpected creation answer")
        return c

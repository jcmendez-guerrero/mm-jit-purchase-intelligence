"""Customers of special orders, through the writer's internal contact routes (contracts/siweb-contacts-internal.md).

Only the Siweb reference and name are stored with an order; phone and e-mail are read for one request and never kept, logged or
audited (AGENTS.md rule 7b). With MMI_CUSTOMERS_ENABLED off every call answers `customers_unavailable` and orders work without customers.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import httpx
from audit.chain import append as audit
from sqlalchemy.engine import Connection

from special_orders import SpecialOrderError
from special_orders.orders import bump, get_order

FRESH = timedelta(minutes=5)
UNAVAILABLE = SpecialOrderError("customers_unavailable", 503)


class ContactsApi(Protocol):
    def search(self, q: str) -> list[dict[str, Any]]: ...
    def detail(self, ref: int) -> dict[str, Any]: ...
    def create(self, body: dict[str, Any]) -> dict[str, Any]: ...


class HttpContactsApi:
    """Calls the writer with a service token for its audience; no body is ever logged."""

    def __init__(self, base_url: str, token: Callable[[], str], client: httpx.Client | None = None) -> None:
        self._base, self._token, self._http = base_url.rstrip("/"), token, client or httpx.Client(timeout=20)

    def _call(self, method: str, path: str, **kw: Any) -> Any:
        try:
            r = self._http.request(method, self._base + path, headers={"Authorization": f"Bearer {self._token()}"}, **kw)
        except httpx.HTTPError as exc:
            raise UNAVAILABLE from exc
        if r.status_code >= 500:
            raise UNAVAILABLE
        if r.status_code >= 400:
            detail = r.json().get("detail") if r.headers.get("content-type", "").startswith("application/json") else None
            raise SpecialOrderError(detail if isinstance(detail, str) else "request_invalid", r.status_code)
        return r.json()

    def search(self, q: str) -> list[dict[str, Any]]:
        return list(self._call("GET", "/internal/contacts/search", params={"q": q})["matches"])

    def detail(self, ref: int) -> dict[str, Any]:
        return dict(self._call("GET", f"/internal/contacts/{ref}"))

    def create(self, body: dict[str, Any]) -> dict[str, Any]:
        return dict(self._call("POST", "/internal/contacts", json=body))

    def __repr__(self) -> str:
        return "HttpContactsApi(token=***)"


def contacts_from_env() -> ContactsApi | None:
    if os.environ.get("MMI_CUSTOMERS_ENABLED") != "1" or not os.environ.get("MMI_WRITER_URL"):
        return None
    from mmi_common.servicetoken import service_token

    return HttpContactsApi(os.environ["MMI_WRITER_URL"], lambda: service_token("api://mmi-siweb-cost-writer", "svc-procurement", ["contacts-caller"]))


def _api(api: ContactsApi | None) -> ContactsApi:
    if api is None:
        raise UNAVAILABLE
    return api


def search(api: ContactsApi | None, q: str) -> list[dict[str, Any]]:
    return [{k: m.get(k) for k in ("customer_ref", "name", "phone_masked", "email_masked")} for m in _api(api).search(q)]


def detail(api: ContactsApi | None, ref: int) -> dict[str, Any]:
    d = _api(api).detail(ref)
    return {k: d.get(k) for k in ("customer_ref", "name", "phone", "email")}


def create(api: ContactsApi | None, name: str, phone: str | None, email: str | None, actor: str, auth_time: datetime | None, confirm_no_duplicate: bool,
           now: datetime | None = None) -> dict[str, Any]:
    """FR-016: a duplicate check first; a probable match is returned (409) unless the user confirmed it is a different person."""
    now = now or datetime.now(UTC)
    if auth_time is None or now - (auth_time if auth_time.tzinfo else auth_time.replace(tzinfo=UTC)) > FRESH:
        raise SpecialOrderError("auth_mfa_stale", 403)
    c = _api(api)
    matches = list({m["customer_ref"]: m for q in (phone, email) if q for m in c.search(q)}.values())      # found by both: listed once
    if matches and not confirm_no_duplicate:
        err = SpecialOrderError("customer_probable_duplicate", 409)
        err.matches = [{k: m.get(k) for k in ("customer_ref", "name", "phone_masked", "email_masked")} for m in matches]  # type: ignore[attr-defined]
        raise err
    made = c.create({"name": name, "phone": phone, "email": email, "actor_ref": actor, "mfa_auth_time": auth_time.isoformat(), "lookup_done_at": now.isoformat()})
    return {"customer_ref": int(made["customer_ref"]), "name": str(made["name"])[:120]}


def link(conn: Connection, order_id: str, version: int, customer_ref: int, name: str, actor: str, now: datetime | None = None) -> int:
    """Stores only the reference and name with the order (FR-015)."""
    now = now or datetime.now(UTC)
    o = get_order(conn, order_id)
    if o.closed_at is not None or o.customer_state in ("blocked", "deleted"):
        raise SpecialOrderError("customer_blocked", 403)
    v = bump(conn, o, version, actor, now, customer_ref=customer_ref, customer_name=name.strip()[:120], customer_state="active")
    audit(conn, actor, "special_order.customer_linked", "special_order", order_id, after={"customer_ref": customer_ref}, now=now)
    return v



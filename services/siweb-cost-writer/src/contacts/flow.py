"""Rules for contact reads and the one contact creation (contracts/siweb-contacts-internal.md). Checked before any request is built.

Nothing typed or returned (name, phone, e-mail) is logged or written to the audit: the audit holds the actor, the operation, the
outcome and the resulting customer reference only (AGENTS.md rule 7b).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.engine import Engine
from writer.audit import record
from writer.client import PermanentError, TransientError

from contacts.allowlist import ContactRefused
from contacts.client import Contact, ContactsClient

FRESH = timedelta(minutes=5)


class ContactError(Exception):
    def __init__(self, code: str, status: int) -> None:
        super().__init__(code)
        self.code, self.status = code, status


UNAVAILABLE = ContactError("customers_unavailable", 503)


def mask_phone(p: str | None) -> str | None:
    return None if not p else "•" * max(len(p) - 3, 0) + p[-3:]


def mask_email(e: str | None) -> str | None:
    if not e or "@" not in e:
        return None
    local, domain = e.split("@", 1)
    return f"{local[:1]}•••@{domain}"


def _digits(p: str | None) -> str:
    return "".join(ch for ch in p or "" if ch.isdigit())


def _aware(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


@dataclass
class ContactsService:
    client: ContactsClient | None          # None while MMI_CUSTOMERS_ENABLED is off
    engine: Engine | None

    def _call(self, fn: Any, *args: Any) -> Any:
        if self.client is None:
            raise UNAVAILABLE
        try:
            return fn(*args)
        except (ContactRefused, TransientError, PermanentError) as exc:     # a TBD path, an outage or an unusable answer: the order goes on without a customer
            raise UNAVAILABLE from exc

    def search(self, q: str) -> list[dict[str, Any]]:
        q = q.strip()
        if not 2 <= len(q) <= 80:
            raise ContactError("request_invalid", 422)
        found: list[Contact] = self._call(self.client.search if self.client else None, q)
        return [{"customer_ref": c.ref, "name": c.name, "phone_masked": mask_phone(c.phone), "email_masked": mask_email(c.email)} for c in found[:20]]

    def detail(self, ref: int) -> dict[str, Any]:
        c: Contact | None = self._call(self.client.detail if self.client else None, ref)
        if c is None:
            raise ContactError("unknown_customer", 404)
        return {"customer_ref": c.ref, "name": c.name, "phone": c.phone, "email": c.email}

    def create(self, name: str, phone: str | None, email: str | None, actor_ref: str, mfa_auth_time: datetime, lookup_done_at: datetime,
               now: datetime | None = None) -> dict[str, Any]:
        """Every attempt is audited with its outcome (FR-016): refused, failed, or created."""
        now = now or datetime.now(UTC)
        try:
            c, recovered = self._create(name.strip(), (phone or "").strip() or None, (email or "").strip() or None, mfa_auth_time, lookup_done_at, now)
        except ContactError as exc:
            self._audit(actor_ref, "contact.create_failed" if exc.status >= 500 else "contact.create_refused", {"outcome": exc.code}, now)
            raise
        self._audit(actor_ref, "contact.created", {"customer_ref": c.ref, "recovered": recovered}, now)
        return {"customer_ref": c.ref, "name": c.name}

    def _audit(self, actor_ref: str, action: str, detail: dict[str, Any], now: datetime) -> None:
        if self.engine is None:                                                # no database configured: the contact routes are off
            return
        with self.engine.begin() as conn:
            record(conn, str(uuid.uuid4()), actor_ref, action, detail=detail, now=now)

    def _create(self, name: str, phone: str | None, email: str | None, mfa_auth_time: datetime, lookup_done_at: datetime, now: datetime) -> tuple[Contact, bool]:
        if not 1 <= len(name) <= 120 or not (phone or email) or (phone and len(phone) > 30) or (email and (len(email) > 120 or "@" not in email)):
            raise ContactError("request_invalid", 422)
        if now - _aware(mfa_auth_time) > FRESH:
            raise ContactError("auth_mfa_stale", 403)
        if now - _aware(lookup_done_at) > FRESH:
            raise ContactError("request_invalid", 422)                        # a duplicate lookup must come first
        if self.client is None:
            raise UNAVAILABLE
        try:
            known = self._find_same(name, phone, email)                        # an earlier attempt with a lost answer may have created it
            if known is not None:
                return known, True
            try:
                return self.client.create(name, phone, email), False
            except (TransientError, PermanentError):
                known = self._find_same(name, phone, email)                    # the contact may exist: never create it twice
                if known is None:
                    raise
                return known, True
        except (ContactRefused, TransientError, PermanentError) as exc:
            raise UNAVAILABLE from exc

    def _find_same(self, name: str, phone: str | None, email: str | None) -> Contact | None:
        """The same name AND the same phone or e-mail: a phone shared by a household is not enough to call it the same person."""
        found: list[Contact] = self.client.search(phone or email or "") if self.client else []
        return next((c for c in found if c.name.strip().casefold() == name.casefold() and (
            (phone and _digits(c.phone) == _digits(phone)) or (email and c.email and c.email.lower() == email.lower()))), None)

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


def _aware(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


@dataclass
class ContactsService:
    client: ContactsClient | None          # None while MMI_CUSTOMERS_ENABLED is off
    engine: Engine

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
        now = now or datetime.now(UTC)
        name, phone, email = name.strip(), (phone or "").strip() or None, (email or "").strip() or None
        if not 1 <= len(name) <= 120 or not (phone or email) or (phone and len(phone) > 30) or (email and (len(email) > 120 or "@" not in email)):
            raise ContactError("request_invalid", 422)
        if now - _aware(mfa_auth_time) > FRESH:
            raise ContactError("auth_mfa_stale", 403)
        if now - _aware(lookup_done_at) > FRESH:
            raise ContactError("request_invalid", 422)                        # a duplicate lookup must come first
        if self.client is None:
            raise UNAVAILABLE
        recovered = False
        try:
            c = self.client.create(name, phone, email)
        except ContactRefused as exc:
            raise UNAVAILABLE from exc
        except (TransientError, PermanentError) as exc:
            c = self._find_same(phone, email)                                  # the contact may exist: never create it twice
            if c is None:
                raise UNAVAILABLE from exc
            recovered = True
        with self.engine.begin() as conn:
            record(conn, str(uuid.uuid4()), actor_ref, "contact.created", detail={"customer_ref": c.ref, "recovered": recovered}, now=now)
        return {"customer_ref": c.ref, "name": c.name}

    def _find_same(self, phone: str | None, email: str | None) -> Contact | None:
        if self.client is None:
            return None
        try:
            found = self.client.search(phone or email or "")
        except (ContactRefused, TransientError, PermanentError):
            return None
        return next((c for c in found if (phone and c.phone == phone) or (email and c.email and c.email.lower() == email.lower())), None)

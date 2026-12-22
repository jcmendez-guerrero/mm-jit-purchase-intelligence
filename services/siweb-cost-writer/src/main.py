"""siweb-cost-writer HTTP entrypoint: health, authentication wiring and the internal contact routes of feature 022.

The contact routes accept only procurement-service (role `contacts-caller` on a service token for this audience) and answer
503 `customers_unavailable` while MMI_CUSTOMERS_ENABLED is off or the Siweb contact paths are still TBD (Gate 0).
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import httpx
from contacts.allowlist import CONFIRMED, ContactAllowlist, ContactPaths
from contacts.client import ContactsClient
from contacts.flow import ContactError, ContactsService
from fastapi import Depends, HTTPException, Query
from mmi_common.service import create_service_app
from pydantic import BaseModel, Field
from sqlalchemy import create_engine

app = create_service_app("siweb-cost-writer")
CALLER = "contacts-caller"


def build_contacts(paths: ContactPaths = CONFIRMED, http: httpx.Client | None = None) -> ContactsService:
    from job import writer_token

    engine = create_engine(os.environ["MMI_DATABASE_URL"]) if os.environ.get("MMI_DATABASE_URL") else None
    if os.environ.get("MMI_CUSTOMERS_ENABLED") != "1" or engine is None:
        return ContactsService(None, engine)  # type: ignore[arg-type]
    base = os.environ["MMI_SIWEB_BASE_URL"].rstrip("/")
    parts = urlsplit(base)
    allow = ContactAllowlist(parts.hostname or "", paths, allow_http=parts.scheme == "http" and bool(os.environ.get("MMI_ALLOW_HTTP")))
    from writer.client import StaticToken

    return ContactsService(ContactsClient(http or httpx.Client(timeout=15), base, allow, StaticToken(writer_token())), engine)


def contacts() -> ContactsService:
    if not hasattr(app.state, "contacts"):
        app.state.contacts = build_contacts()
    return app.state.contacts  # type: ignore[no-any-return]


class NewContact(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=120)
    actor_ref: str = Field(min_length=1, max_length=120)
    mfa_auth_time: datetime
    lookup_done_at: datetime


def _run(fn: Any) -> Any:
    try:
        return fn()
    except ContactError as exc:
        raise HTTPException(exc.status, exc.code) from exc


@app.get("/internal/contacts/search")
def search(q: str = Query(min_length=2, max_length=80), _p: Any = Depends(app.state.require_roles(CALLER))) -> dict[str, Any]:
    return {"matches": _run(lambda: contacts().search(q))}


@app.get("/internal/contacts/{ref}")
def detail(ref: int, _p: Any = Depends(app.state.require_roles(CALLER))) -> dict[str, Any]:
    return _run(lambda: contacts().detail(ref))  # type: ignore[no-any-return]


@app.post("/internal/contacts", status_code=201)
def create(body: NewContact, _p: Any = Depends(app.state.require_roles(CALLER))) -> dict[str, Any]:
    return _run(lambda: contacts().create(body.name, body.phone, body.email, body.actor_ref, body.mfa_auth_time, body.lookup_done_at))  # type: ignore[no-any-return]

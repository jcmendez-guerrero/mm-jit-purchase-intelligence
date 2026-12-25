"""Registering and editing special orders (feature 022, US1). Audit entries never hold the customer's name or a product description."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import astuple, dataclass
from datetime import UTC, date, datetime
from typing import Any

from audit.chain import append as audit
from db.tables import product_refs, special_order_lines, special_orders
from sqlalchemy import insert as sql_insert
from sqlalchemy import select, update
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from special_orders import (
    CANCELLED,
    DESCRIPTION_MAX,
    FINAL,
    IN_PROPOSAL,
    ORDERED,
    PENDING,
    PENDING_LINK,
    RECEIVED,
    SpecialOrderError,
    committed_qty,
)
from special_orders.draft_sync import apply_line_change, lock_proposals

INVALID = "special_order_invalid_line"


@dataclass(frozen=True)
class NewLine:
    qty: int
    sku: str | None = None
    description: str | None = None


def resolve_sku(conn: Connection, sku: str) -> int:
    rows = conn.execute(select(product_refs.c.variant_id).where(product_refs.c.sku == sku.strip())).all()
    if len(rows) != 1:                                   # unknown or ambiguous: never guessed
        raise SpecialOrderError(INVALID, 422)
    return int(rows[0].variant_id)


def _checked(conn: Connection, ln: NewLine) -> tuple[int | None, str | None]:
    desc = (ln.description or "").strip() or None
    if not isinstance(ln.qty, int) or isinstance(ln.qty, bool) or ln.qty < 1 or bool(ln.sku) == bool(desc):
        raise SpecialOrderError(INVALID, 422)
    if desc is not None and len(desc) > DESCRIPTION_MAX:
        raise SpecialOrderError(INVALID, 422)
    return (resolve_sku(conn, ln.sku), None) if ln.sku else (None, desc)


def _by_key(conn: Connection, key: str | None, digest: str) -> str | None:
    """The order this key created. The same key with other content is refused: answering with the first order would drop the change (T102)."""
    row = conn.execute(select(special_orders.c.id, special_orders.c.idempotency_hash).where(special_orders.c.idempotency_key == key)).first() if key else None
    if row is None:
        return None
    if row.idempotency_hash not in (None, digest):
        raise SpecialOrderError("idempotency_key_reuse", 422)
    return str(row.id)


def create_order(conn: Connection, actor: str, lines: list[NewLine], date_needed: date | None = None, idempotency_key: str | None = None,
                 now: datetime | None = None) -> str:
    """A new order; the same idempotency key returns the order it created the first time. Catalogued lines reach the current draft."""
    now = now or datetime.now(UTC)
    digest = hashlib.sha256(json.dumps([[astuple(ln) for ln in lines], _iso(date_needed)]).encode()).hexdigest()
    if idempotency_key:
        done = _by_key(conn, idempotency_key, digest)
        if done:
            return done
    if not lines:
        raise SpecialOrderError(INVALID, 422)
    checked = [(_checked(conn, ln), ln.qty) for ln in lines]
    lock_proposals(conn)
    oid = str(uuid.uuid4())
    try:
        with conn.begin_nested():
            conn.execute(sql_insert(special_orders).values(id=oid, version=1, registered_by=actor, registered_at=now, date_needed=date_needed, customer_state="none",
                                                           idempotency_key=idempotency_key, idempotency_hash=digest if idempotency_key else None, updated_by=actor, updated_at=now))
    except IntegrityError:                                   # the same key arrived twice at once: answer with the order the other request created
        first = _by_key(conn, idempotency_key, digest)
        if first is None:
            raise
        return first
    ids = []
    for (vid, desc), qty in checked:
        lid = str(uuid.uuid4())
        conn.execute(sql_insert(special_order_lines).values(
            id=lid, order_id=oid, variant_id=vid, description=desc, qty=qty, state=PENDING if vid is not None else PENDING_LINK,
            ordered_qty=0, received_qty=0, handed_over_qty=0, flags=[], state_changed_by=actor, state_changed_at=now))
        ids.append(lid)
    audit(conn, actor, "special_order.created", "special_order", oid,
          after={"lines": [{"variant_id": vid, "qty": qty, "uncatalogued": vid is None} for (vid, _), qty in checked]}, now=now)
    for lid in ids:
        apply_line_change(conn, lid, actor, now)
    return oid


def get_order(conn: Connection, order_id: str) -> Any:
    o = conn.execute(select(special_orders).where(special_orders.c.id == order_id)).first()
    if o is None:
        raise SpecialOrderError("unknown_special_order", 404)
    return o


def bump(conn: Connection, o: Any, expected_version: int, actor: str, now: datetime, **values: Any) -> int:
    """Optimistic concurrency on the order (409 special_order_conflict, FR-024)."""
    if o.version != expected_version:
        raise SpecialOrderError("special_order_conflict")
    res = conn.execute(update(special_orders).where(special_orders.c.id == o.id, special_orders.c.version == expected_version)
                       .values(version=expected_version + 1, updated_by=actor, updated_at=now, **values))
    if res.rowcount != 1:
        raise SpecialOrderError("special_order_conflict")
    return int(expected_version) + 1


def edit_order(conn: Connection, order_id: str, actor: str, expected_version: int, quantities: dict[str, int] | None = None,
               date_needed: date | None = None, now: datetime | None = None, clear_date: bool = False) -> int:
    """Change line quantities or the date needed before the lines are ordered from a supplier. A line never asks for less than is already bought for it."""
    now = now or datetime.now(UTC)
    lock_proposals(conn)
    o = get_order(conn, order_id)
    if o.closed_at is not None:                              # closed since the person opened it
        raise SpecialOrderError("special_order_conflict")
    lines = {r.id: r for r in conn.execute(select(special_order_lines).where(special_order_lines.c.order_id == order_id)).all()}
    committed = committed_qty(conn)
    for lid, qty in (quantities or {}).items():
        ln = lines.get(lid)
        if ln is None or not isinstance(qty, int) or qty < 1:
            raise SpecialOrderError(INVALID, 422)
        if ln.state not in (PENDING_LINK, PENDING, IN_PROPOSAL) or qty < int(ln.ordered_qty) + committed.get(lid, 0):
            raise SpecialOrderError("special_order_line_locked")
    needed = date_needed if date_needed is not None or clear_date else o.date_needed
    version = bump(conn, o, expected_version, actor, now, date_needed=needed)
    changed = []
    for lid, qty in (quantities or {}).items():
        if lines[lid].qty != qty:
            conn.execute(update(special_order_lines).where(special_order_lines.c.id == lid).values(qty=qty))
            changed.append({"line_id": lid, "before": int(lines[lid].qty), "after": qty})
            apply_line_change(conn, lid, actor, now)
            if qty == int(lines[lid].ordered_qty):
                _fully_bought(conn, lid, actor, now)
    audit(conn, actor, "special_order.edited", "special_order", order_id, before={"version": o.version, "date_needed": _iso(o.date_needed)},
          after={"version": version, "lines": changed, "date_needed": _iso(needed)}, now=now)
    return version


def _fully_bought(conn: Connection, line_id: str, actor: str, now: datetime) -> None:
    """A line lowered to the units its supplier orders cover has nothing left to propose: ordered, or received when they are already here."""
    from special_orders.states import _move  # states imports this module

    ln = conn.execute(select(special_order_lines).where(special_order_lines.c.id == line_id)).one()
    _move(conn, ln, RECEIVED if int(ln.received_qty) >= int(ln.qty) else ORDERED, actor, now, flags=[])


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def order_json(conn: Connection, o: Any, admin_view: bool = False) -> dict[str, Any]:
    """The special_order.v1 shape. SKU out, never the Siweb variant id; customer fields only while not blocked or deleted."""
    lines = conn.execute(select(special_order_lines, product_refs.c.sku, product_refs.c.name, product_refs.c.status).outerjoin(product_refs, product_refs.c.variant_id == special_order_lines.c.variant_id)
                         .where(special_order_lines.c.order_id == o.id).order_by(special_order_lines.c.id)).all()
    show = o.customer_state in ("active", "needs_review") or admin_view
    review = ["customer_review"] if o.customer_state == "needs_review" else []
    return {
        "id": o.id, "version": int(o.version), "registered_by": o.registered_by, "registered_at": o.registered_at.isoformat(),
        "date_needed": o.date_needed.isoformat() if o.date_needed else None,
        "customer_ref": o.customer_ref if show else None, "customer_name": o.customer_name if show else None, "customer_state": o.customer_state,
        "closed_at": o.closed_at.isoformat() if o.closed_at else None,
        "lines": [{"id": ln.id, "sku": ln.sku, "product_name": ln.name, "description": ln.description, "qty": int(ln.qty), "state": ln.state, "ordered_qty": int(ln.ordered_qty),
                   "received_qty": int(ln.received_qty), "handed_over_qty": int(ln.handed_over_qty),
                   "flags": [*(ln.flags or []), *(["product_inactive"] if ln.status == "discontinued" and ln.state not in FINAL else []), *review]} for ln in lines],
    }


__all__ = ["CANCELLED", "NewLine", "create_order", "edit_order", "get_order", "order_json", "resolve_sku"]

"""Customer data of special orders: blocked at closing or on erasure, opened only by an admin with a reason, deleted 5 years after
closing (FR-018, FR-019, research R8). The audit never holds the customer's name."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from audit.chain import append as audit
from db.tables import special_orders
from sqlalchemy import select, update
from sqlalchemy.engine import Connection

from special_orders import SpecialOrderError
from special_orders.orders import get_order

RETENTION_YEARS = 5
REASONS = ("legal_claim", "authority_request")


def _years_before(now: datetime, years: int) -> datetime:
    try:
        return now.replace(year=now.year - years)
    except ValueError:                                     # 29 February
        return now.replace(year=now.year - years, day=28)


def erase_customer(conn: Connection, customer_ref: int, actor: str, now: datetime | None = None) -> int:
    """GDPR/LOPDGDD erasure request: the customer is blocked in all their orders. The Siweb contact is handled in Siweb."""
    now = now or datetime.now(UTC)
    rows = conn.execute(update(special_orders).where(special_orders.c.customer_ref == customer_ref, special_orders.c.customer_state.in_(("active", "needs_review")))
                        .values(customer_state="blocked", blocked_at=now)).rowcount
    audit(conn, actor, "special_order.customer_blocked", "special_order", "-", after={"customer_ref": customer_ref, "orders": rows, "reason": "erasure"}, now=now)
    return int(rows)


def admin_view(conn: Connection, order_id: str, reason: str, actor: str, now: datetime | None = None) -> dict[str, Any]:
    """The blocked reference and name, for a legal claim or an authority's request only; who, when and why are audited."""
    if reason not in REASONS:
        raise SpecialOrderError("request_invalid", 422)
    o = get_order(conn, order_id)
    if o.customer_state != "blocked":
        raise SpecialOrderError("customer_blocked", 403) if o.customer_state == "deleted" else SpecialOrderError("request_invalid", 422)
    audit(conn, actor, "special_order.customer_viewed", "special_order", order_id, after={"customer_ref": o.customer_ref, "reason": reason}, now=now or datetime.now(UTC))
    return {"customer_ref": o.customer_ref, "customer_name": o.customer_name}


def delete_expired(conn: Connection, now: datetime | None = None) -> int:
    """Deletes customer data 5 years after the order closed; the order itself stays, without a customer."""
    now = now or datetime.now(UTC)
    ids = conn.execute(select(special_orders.c.id).where(special_orders.c.closed_at.is_not(None), special_orders.c.closed_at <= _years_before(now, RETENTION_YEARS),
                                                         special_orders.c.customer_ref.is_not(None))).scalars().all()
    if ids:
        conn.execute(update(special_orders).where(special_orders.c.id.in_(ids)).values(customer_ref=None, customer_name=None, customer_state="deleted"))
        audit(conn, "system", "special_order.customer_deleted", "special_order", "-", after={"count": len(ids)}, now=now)
    return len(ids)

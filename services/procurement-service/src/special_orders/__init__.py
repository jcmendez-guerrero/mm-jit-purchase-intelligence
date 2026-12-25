"""Special orders (feature 022): products bought because somebody asked for them.

Customer data is the Siweb reference and name only (AGENTS.md rule 7b). The short product name of an uncatalogued line is not a
note, but it is never logged, exported, sent in events or used in a decision.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from db.tables import approvals, product_refs, proposals, special_order_allocations, special_order_lines
from sqlalchemy import select
from sqlalchemy.engine import Connection

PENDING_LINK, PENDING, IN_PROPOSAL, ORDERED, RECEIVED, HANDED_OVER, CANCELLED = (
    "pending_link", "pending", "in_proposal", "ordered", "received", "handed_over", "cancelled")
LINE_STATES = (PENDING_LINK, PENDING, IN_PROPOSAL, ORDERED, RECEIVED, HANDED_OVER, CANCELLED)
FINAL = (HANDED_OVER, CANCELLED)
TRANSITIONS: dict[str, frozenset[str]] = {
    PENDING_LINK: frozenset({PENDING, CANCELLED}),
    PENDING: frozenset({IN_PROPOSAL, ORDERED, RECEIVED, CANCELLED}),        # ordered or received: lowered to the units already bought
    IN_PROPOSAL: frozenset({PENDING, ORDERED, RECEIVED, CANCELLED}),
    ORDERED: frozenset({RECEIVED, CANCELLED}),
    RECEIVED: frozenset({HANDED_OVER, CANCELLED}),
    HANDED_OVER: frozenset(),
    CANCELLED: frozenset(),
}
CUSTOMER_STATES = ("none", "active", "blocked", "deleted", "needs_review")
DESCRIPTION_MAX = 120


class SpecialOrderError(Exception):
    """Carries a stable error code (packages/contracts/errors/error_codes.json)."""

    def __init__(self, code: str, status: int = 409) -> None:
        super().__init__(code)
        self.code, self.status = code, status


def held_qty(conn: Connection, exclude: str | None = None, week: str | None = None, drafts: bool = True) -> dict[str, int]:
    """Units per order line that a live proposal already buys and no supplier order covers yet: they are never proposed again (FR-012).

    ``exclude`` leaves one proposal out. ``week`` leaves out that week's submitted proposal, which a new one for the week replaces.
    """
    out: dict[str, int] = defaultdict(int)
    for r in conn.execute(select(special_order_allocations, proposals.c.status, proposals.c.week)
                          .join(proposals, proposals.c.id == special_order_allocations.c.proposal_id)
                          .where(special_order_allocations.c.inbound_order_id.is_(None), proposals.c.status != "superseded")).all():
        if r.proposal_id == exclude or (r.status == "draft" and not drafts) or (r.status == "submitted" and r.week == week):
            continue
        out[r.line_id] += int(r.qty)
    return out


def committed_qty(conn: Connection, approved_before: datetime | None = None) -> dict[str, int]:
    """Units per order line in an approved or exported proposal whose supplier order is not confirmed yet: a person already decided to buy them.
    ``approved_before`` keeps only proposals approved before that moment."""
    q = (select(special_order_allocations.c.line_id, special_order_allocations.c.qty).join(proposals, proposals.c.id == special_order_allocations.c.proposal_id)
         .where(special_order_allocations.c.inbound_order_id.is_(None), proposals.c.status.in_(("approved", "exported"))))
    if approved_before is not None:
        q = q.where(proposals.c.id.in_(select(approvals.c.proposal_id).where(approvals.c.decision == "approved", approvals.c.decided_at < approved_before)))
    out: dict[str, int] = defaultdict(int)
    for r in conn.execute(q).all():
        out[r.line_id] += int(r.qty)
    return out


def open_special_qty(conn: Connection, week: str | None = None) -> dict[int, int]:
    """Units a new proposal must add to the calculated need, per variant (research R3): asked for, not ordered from a supplier, and not already in
    a proposal on its way to one. Units in another draft count, because storing the new proposal moves them. Inactive products are not proposed."""
    out: dict[int, int] = defaultdict(int)
    held = held_qty(conn, week=week, drafts=False)
    rows = conn.execute(select(special_order_lines, product_refs.c.status).outerjoin(product_refs, product_refs.c.variant_id == special_order_lines.c.variant_id).where(
        special_order_lines.c.variant_id.is_not(None), special_order_lines.c.state.in_((PENDING, IN_PROPOSAL)))).all()
    for r in rows:
        if r.status != "discontinued":
            out[int(r.variant_id)] += max(int(r.qty) - int(r.ordered_qty) - held.get(r.id, 0), 0)
    return {k: v for k, v in out.items() if v > 0}


def incoming_special(conn: Connection) -> dict[int, int]:
    """Units on their way from a supplier for an order: they are not stock for the calculated need."""
    out: dict[int, int] = defaultdict(int)
    for r in conn.execute(select(special_order_lines).where(special_order_lines.c.variant_id.is_not(None), special_order_lines.c.state.not_in(FINAL))).all():
        out[int(r.variant_id)] += max(int(r.ordered_qty) - int(r.received_qty), 0)
    return {k: v for k, v in out.items() if v > 0}


def reserved_received(conn: Connection) -> dict[int, int]:
    """Units received for an order and not yet handed over: on the shelf but not available stock (FR-012, research R6)."""
    out: dict[int, int] = defaultdict(int)
    rows = conn.execute(select(special_order_lines.c.variant_id, special_order_lines.c.received_qty, special_order_lines.c.handed_over_qty).where(
        special_order_lines.c.variant_id.is_not(None), special_order_lines.c.state.not_in(FINAL))).all()
    for r in rows:
        out[int(r.variant_id)] += max(int(r.received_qty) - int(r.handed_over_qty), 0)
    return {k: v for k, v in out.items() if v > 0}

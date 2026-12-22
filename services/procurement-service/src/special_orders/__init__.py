"""Special orders (feature 022): products bought because somebody asked for them.

Customer data is the Siweb reference and name only (AGENTS.md rule 7b). The short product name of an uncatalogued line is not a
note, but it is never logged, exported, sent in events or used in a decision.
"""

from __future__ import annotations

from collections import defaultdict

from db.tables import special_order_lines
from sqlalchemy import select
from sqlalchemy.engine import Connection

PENDING_LINK, PENDING, IN_PROPOSAL, ORDERED, RECEIVED, HANDED_OVER, CANCELLED = (
    "pending_link", "pending", "in_proposal", "ordered", "received", "handed_over", "cancelled")
LINE_STATES = (PENDING_LINK, PENDING, IN_PROPOSAL, ORDERED, RECEIVED, HANDED_OVER, CANCELLED)
FINAL = (HANDED_OVER, CANCELLED)
TRANSITIONS: dict[str, frozenset[str]] = {
    PENDING_LINK: frozenset({PENDING, CANCELLED}),
    PENDING: frozenset({IN_PROPOSAL, CANCELLED}),
    IN_PROPOSAL: frozenset({PENDING, ORDERED, CANCELLED}),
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


def open_special_qty(conn: Connection) -> dict[int, int]:
    """Units asked for and not yet ordered from a supplier, per variant: what a proposal must add to the calculated need (research R3)."""
    out: dict[int, int] = defaultdict(int)
    rows = conn.execute(select(special_order_lines.c.variant_id, special_order_lines.c.qty, special_order_lines.c.ordered_qty).where(
        special_order_lines.c.variant_id.is_not(None), special_order_lines.c.state.in_((PENDING, IN_PROPOSAL)))).all()
    for r in rows:
        out[int(r.variant_id)] += max(int(r.qty) - int(r.ordered_qty), 0)
    return {k: v for k, v in out.items() if v > 0}


def reserved_received(conn: Connection) -> dict[int, int]:
    """Units received for an order and not yet handed over: on the shelf but not available stock (FR-012, research R6)."""
    out: dict[int, int] = defaultdict(int)
    rows = conn.execute(select(special_order_lines.c.variant_id, special_order_lines.c.received_qty, special_order_lines.c.handed_over_qty).where(
        special_order_lines.c.variant_id.is_not(None), special_order_lines.c.state.not_in(FINAL))).all()
    for r in rows:
        out[int(r.variant_id)] += max(int(r.received_qty) - int(r.handed_over_qty), 0)
    return {k: v for k, v in out.items() if v > 0}

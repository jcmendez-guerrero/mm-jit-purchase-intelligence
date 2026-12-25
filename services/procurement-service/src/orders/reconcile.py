"""T099: match later stock receipts to confirmed orders so inbound quantities are not double counted.

Receipt movements (reason purchase_receipt) reference the ERP purchase either as a plain id or as "Compra #n". When the buyer
linked an order to an ERP purchase number it matches exactly; otherwise receipts are matched first-in-first-out to the oldest
open order lines of the same variant. Each movement is applied once. Quantity beyond what was ordered is reported, never
silently added to an order.

A person may mark units received by hand when no movement matched (feature 022, FR-022). A movement for them that arrives later only
confirms them: it does not receive other units.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from costs.lot_costs import record_lot_cost
from db.tables import (
    inbound_order_lines,
    inbound_orders,
    receipt_matches,
    special_order_allocations,
    special_order_lines,
)
from proposals.publisher import BlobWriter
from special_orders import FINAL
from special_orders.draft_sync import lock_proposals
from special_orders.states import on_received
from sqlalchemy import insert, select, update
from sqlalchemy.engine import Connection

_PLAIN = re.compile(r"^\s*(\d+)\s*$")
# shortcut: for this many days the next movement of the variant counts as the one for the units marked by hand, even if it is for other goods; if that
# happens, those goods can be marked by hand too. Link movements to orders by the ERP purchase number when Siweb gives it reliably.
MANUAL_MATCH_DAYS = 14
_COMPRA = re.compile(r"^\s*compra\s*#?\s*(\d+)\s*$", re.IGNORECASE)


def parse_purchase_ref(text: str | int | None) -> int | None:
    if text is None:
        return None
    if isinstance(text, int):
        return text
    m = _PLAIN.match(text) or _COMPRA.match(text)
    return int(m.group(1)) if m else None


@dataclass(frozen=True)
class Receipt:
    movement_id: int
    variant_id: int
    qty: int
    reference: str | int | None = None
    lot: str | None = None            # batch number on the receipt movement, when the ERP gave one


@dataclass
class ReconcileResult:
    matched: int = 0
    already_applied: int = 0
    unmatched: list[tuple[int, str]] = field(default_factory=list)     # (movement_id, reason)
    excess: list[tuple[int, int]] = field(default_factory=list)        # (movement_id, units beyond the order)
    pairs: set[tuple[int, str]] = field(default_factory=set)           # (variant_id, supplier_id) newly received: their lot cost may have changed


def reconcile_receipts(conn: Connection, receipts: list[Receipt], now: datetime | None = None, writer: BlobWriter | None = None) -> ReconcileResult:
    now = now or datetime.now(UTC)
    res = ReconcileResult()
    if conn.execute(select(special_order_lines.c.id).where(special_order_lines.c.variant_id.in_({r.variant_id for r in receipts}),
                                                           special_order_lines.c.state.not_in(FINAL)).limit(1)).first():
        lock_proposals(conn)                                     # like every change of an order (T093); other receipts need not wait nor make people wait
    for r in sorted(receipts, key=lambda x: x.movement_id):
        if r.qty <= 0:
            res.unmatched.append((r.movement_id, "not_a_receipt"))
            continue
        if conn.execute(select(receipt_matches.c.movement_id).where(receipt_matches.c.movement_id == r.movement_id)).first():
            res.already_applied += 1
            continue
        ref = parse_purchase_ref(r.reference)
        q = (select(inbound_order_lines, inbound_orders.c.confirmed_at, inbound_orders.c.erp_purchase_ref)
             .join(inbound_orders, inbound_orders.c.id == inbound_order_lines.c.order_id)
             .where(inbound_order_lines.c.variant_id == r.variant_id, inbound_orders.c.status != "cancelled",
                    (inbound_order_lines.c.received_qty < inbound_order_lines.c.qty)
                    | ((inbound_order_lines.c.manual_qty > 0) & (inbound_order_lines.c.manual_at >= now - timedelta(days=MANUAL_MATCH_DAYS))))
             .order_by(inbound_orders.c.confirmed_at, inbound_orders.c.id))
        candidates = conn.execute(q).all()
        exact = [c for c in candidates if ref is not None and c.erp_purchase_ref == ref]
        pool = exact or candidates
        if not pool:
            res.unmatched.append((r.movement_id, "no_open_order"))
            continue
        left, first_order = r.qty, None
        for line in pool:                                        # units already marked by hand come first: this movement is most likely theirs
            recent = line.manual_qty > 0 and _aware(line.manual_at) >= now - timedelta(days=MANUAL_MATCH_DAYS)
            take = min(left, line.manual_qty) if recent else 0
            if take <= 0:
                continue
            conn.execute(update(inbound_order_lines).where(inbound_order_lines.c.order_id == line.order_id, inbound_order_lines.c.variant_id == line.variant_id)
                         .values(manual_qty=line.manual_qty - take))
            first_order = first_order or line.order_id
            if writer is not None:
                _record_lot(conn, writer, line, r, take, now)
                res.pairs.add((line.variant_id, _supplier_of(conn, line.order_id)))
            left -= take
        by_hand = r.qty - left
        for line in pool:
            take = min(left, line.qty - line.received_qty)
            if take <= 0:
                continue
            conn.execute(update(inbound_order_lines).where(inbound_order_lines.c.order_id == line.order_id, inbound_order_lines.c.variant_id == line.variant_id)
                         .values(received_qty=line.received_qty + take))
            first_order = first_order or line.order_id
            if writer is not None:
                _record_lot(conn, writer, line, r, take, now)
                res.pairs.add((line.variant_id, _supplier_of(conn, line.order_id)))
            left -= take
            _refresh_status(conn, line.order_id)
            if left == 0:
                break
        conn.execute(insert(receipt_matches).values(movement_id=r.movement_id, order_id=first_order, variant_id=r.variant_id, qty=r.qty - left, matched_at=now))
        on_received(conn, r.variant_id, r.qty - left - by_hand, "system", now)       # feature 022: oldest special orders first; the rest is normal stock
        if left:
            res.excess.append((r.movement_id, left))
        res.matched += 1
    return res


def receive_by_hand(conn: Connection, line_id: str, variant_id: int, qty: int, now: datetime) -> None:
    """Units of a special order marked received by a person: their supplier order no longer expects them. The orders that cover the line come first."""
    covering = set(conn.execute(select(special_order_allocations.c.inbound_order_id).where(
        special_order_allocations.c.line_id == line_id, special_order_allocations.c.inbound_order_id.is_not(None))).scalars())
    rows = conn.execute(select(inbound_order_lines, inbound_orders.c.confirmed_at).join(inbound_orders, inbound_orders.c.id == inbound_order_lines.c.order_id)
                        .where(inbound_order_lines.c.variant_id == variant_id, inbound_order_lines.c.received_qty < inbound_order_lines.c.qty,
                               inbound_orders.c.status != "cancelled").order_by(inbound_orders.c.confirmed_at, inbound_orders.c.id)).all()
    left = qty
    for ln in sorted(rows, key=lambda x: x.order_id not in covering):
        take = min(left, ln.qty - ln.received_qty)
        if take <= 0:
            break
        conn.execute(update(inbound_order_lines).where(inbound_order_lines.c.order_id == ln.order_id, inbound_order_lines.c.variant_id == variant_id)
                     .values(received_qty=ln.received_qty + take, manual_qty=ln.manual_qty + take, manual_at=now))
        _refresh_status(conn, ln.order_id)
        left -= take


def _aware(ts: datetime) -> datetime:
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


def _refresh_status(conn: Connection, order_id: str) -> None:
    lines = conn.execute(select(inbound_order_lines).where(inbound_order_lines.c.order_id == order_id)).all()
    received = sum(x.received_qty for x in lines)
    status = "received" if all(x.received_qty >= x.qty for x in lines) else "partially_received" if received else "confirmed"
    conn.execute(update(inbound_orders).where(inbound_orders.c.id == order_id).values(status=status))


def _supplier_of(conn: Connection, order_id: str) -> str:
    return str(conn.execute(select(inbound_orders.c.supplier_id).where(inbound_orders.c.id == order_id)).scalar_one())


def _record_lot(conn: Connection, writer: BlobWriter, line: Any, receipt: Receipt, qty: int, now: datetime) -> None:
    """The confirmed order cost becomes the acquisition cost of the received lot (FR-040). Without a batch number the lot is the order."""
    record_lot_cost(conn, writer, variant_id=line.variant_id, supplier_id=_supplier_of(conn, line.order_id), lot=receipt.lot or f"order-{line.order_id[:8]}",
                    unit_cost=Decimal(str(line.confirmed_cost_with_recargo)), source="confirmed_order", actor="system:receipt-match", quantity=qty,
                    order_ref=line.order_id, received_at=now, now=now)

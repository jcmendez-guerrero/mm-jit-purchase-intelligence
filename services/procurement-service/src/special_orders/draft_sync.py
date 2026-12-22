"""Research R4: a registered, edited or cancelled special order changes the current draft in the same transaction (FR-006).

Only a ``draft`` proposal changes; a submitted, approved or exported one never does (FR-008), and the next generation includes the
order instead. The person who made the change becomes an editor of the proposal, so they cannot approve it (FR-009).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from allocation.common import round_up
from audit.chain import append as audit
from costs.resolve import resolve_cost
from costs.rules import load_rules
from db.tables import (
    product_refs,
    proposal_lines,
    proposals,
    special_order_allocations,
    special_order_lines,
    supplier_costs,
    supplier_order_groups,
    suppliers,
)
from proposals.edit import _group_totals
from proposals.generate import NAMESPACE
from sqlalchemy import delete, insert, select, update
from sqlalchemy.engine import Connection

from special_orders import IN_PROPOSAL, PENDING


def current_draft(conn: Connection) -> Any:
    return conn.execute(select(proposals).where(proposals.c.status == "draft").order_by(proposals.c.created_at.desc()).limit(1)).first()


def mark_edited(conn: Connection, p: Any, actor: str, now: datetime) -> int:
    """New version, the actor as last editor and in the list of everyone who edited (research R4)."""
    version = p.version + 1
    conn.execute(update(proposals).where(proposals.c.id == p.id).values(
        version=version, last_edited_by=actor, edited_by=sorted(set(p.edited_by or []) | {actor}), updated_at=now))
    return version


def _best_offer(conn: Connection, variant_id: int, now: datetime) -> tuple[str, Decimal, int, int] | None:
    """(supplier, unit cost, pack, minimum) for a variant with no draft line: preferred supplier first, then lowest cost."""
    from terms.resolve import resolve_effective

    ref = conn.execute(select(product_refs.c.product_id).where(product_refs.c.variant_id == variant_id)).first()
    if ref is None:
        return None
    active = {r.id for r in conn.execute(select(suppliers.c.id).where(suppliers.c.status == "active", suppliers.c.classification != "non_purchasing")).all()}
    cands = {r.supplier_id for r in conn.execute(select(supplier_costs.c.supplier_id).where(
        supplier_costs.c.product_id == ref.product_id, supplier_costs.c.superseded_by.is_(None),
        (supplier_costs.c.variant_id.is_(None)) | (supplier_costs.c.variant_id == variant_id))).all()} & active
    rules, best = load_rules(conn), None
    for sid in sorted(cands):
        res = resolve_cost(conn, int(ref.product_id), sid, rules, variant_id, now)
        if res.cost is None or not res.usable or res.cost.currency != "EUR":
            continue
        c = res.cost
        eff = resolve_effective(conn, sid, variant_id, now, erp={"source": c.source, "lead_time_days": c.lead_time_days, "pack_size": c.pack_size,
                                                                 "min_order_qty": c.min_order_qty})
        if eff.disabled:
            continue
        key = (not eff.preferred, Decimal(str(c.cost_with_recargo)), sid)
        if best is None or key < best[0]:
            best = (key, (sid, Decimal(str(c.cost_with_recargo)), eff.pack_multiple or 1, eff.min_qty_units or 0))
    return None if best is None else best[1]


def _write_group(conn: Connection, proposal_id: str, supplier_id: str, now: datetime) -> None:
    g = _group_totals(conn, proposal_id, supplier_id, now)
    where = (supplier_order_groups.c.proposal_id == proposal_id) & (supplier_order_groups.c.supplier_id == supplier_id)
    if conn.execute(select(supplier_order_groups.c.supplier_id).where(where)).first():
        conn.execute(update(supplier_order_groups).where(where).values(**g, shortfall_options=[]))
    elif g["subtotal"] > 0:
        conn.execute(insert(supplier_order_groups).values(proposal_id=proposal_id, supplier_id=supplier_id, **g, shortfall_options=[]))


def _orders_of(conn: Connection, proposal_id: str, variant_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(select(special_order_lines.c.order_id, special_order_allocations.c.qty).join(
        special_order_lines, special_order_lines.c.id == special_order_allocations.c.line_id).where(
        special_order_allocations.c.proposal_id == proposal_id, special_order_allocations.c.variant_id == variant_id)
        .order_by(special_order_lines.c.order_id)).all()
    return [{"order_id": r.order_id, "qty": int(r.qty)} for r in rows]


def apply_line_change(conn: Connection, line_id: str, actor: str, now: datetime) -> bool:
    """Bring the draft in step with one order line (added, quantity changed or cancelled). Returns True when a draft changed."""
    p = current_draft(conn)
    if p is None:
        return False
    ln = conn.execute(select(special_order_lines).where(special_order_lines.c.id == line_id)).first()
    alloc = conn.execute(select(special_order_allocations).where(special_order_allocations.c.line_id == line_id,
                                                                  special_order_allocations.c.proposal_id == p.id)).first()
    before = int(alloc.qty) if alloc else 0
    wanted = max(int(ln.qty) - int(ln.ordered_qty), 0) if ln.variant_id is not None and ln.state in (PENDING, IN_PROPOSAL) else 0
    delta = wanted - before
    if delta == 0:
        return False
    vid = int(ln.variant_id) if ln.variant_id is not None else int(alloc.variant_id)
    row = conn.execute(select(proposal_lines).where(proposal_lines.c.proposal_id == p.id, proposal_lines.c.variant_id == vid)).first()
    if row is None and delta > 0:
        offer = _best_offer(conn, vid, now)
        if offer is None:
            return False                                       # no supplier or cost: the order stays pending and is listed for the buyer (FR-010)
        sid, unit, pack, moq = offer
        qty = round_up(max(delta, moq), pack)
        ref = conn.execute(select(product_refs.c.product_id).where(product_refs.c.variant_id == vid)).first()
        conn.execute(insert(proposal_lines).values(
            id=str(uuid.uuid5(NAMESPACE, f"{p.id}:{vid}")), proposal_id=p.id, variant_id=vid, product_id=int(ref.product_id), supplier_id=sid, qty=qty,
            unit_cost_with_recargo=unit, line_total=unit * qty, forecast_or_policy="special_order", safety_stock=None,
            constraints_applied=["pack_multiple"] if qty > delta else [], risk="medium", confidence="high",
            explanation={"version": 1, "policy": "special_order", "need": delta, "supplier": {"chosen": sid, "reason": "special_order"}},
            alternatives_compared=[], manual_override=False, topup=False, special_order_qty=0))
        row = conn.execute(select(proposal_lines).where(proposal_lines.c.proposal_id == p.id, proposal_lines.c.variant_id == vid)).first()
        new_qty = qty
    elif row is None:
        return False
    else:
        pack = 1
        res = resolve_cost(conn, int(row.product_id), row.supplier_id, load_rules(conn), vid, now)
        if res.cost is not None:
            pack = res.cost.pack_size or 1
        new_qty = max(round_up(int(row.qty) + delta, pack), 0) if delta > 0 else max(int(row.qty) + delta, 0)
    special = max(int(row.special_order_qty) + delta, 0)
    if alloc and wanted == 0:
        conn.execute(delete(special_order_allocations).where(special_order_allocations.c.line_id == line_id, special_order_allocations.c.proposal_id == p.id))
    elif alloc:
        conn.execute(update(special_order_allocations).where(special_order_allocations.c.line_id == line_id, special_order_allocations.c.proposal_id == p.id)
                     .values(qty=wanted))
    else:
        conn.execute(insert(special_order_allocations).values(line_id=line_id, proposal_id=p.id, variant_id=vid, qty=wanted))
    if wanted and ln.state == PENDING:
        conn.execute(update(special_order_lines).where(special_order_lines.c.id == line_id).values(state=IN_PROPOSAL, state_changed_by=actor, state_changed_at=now))
    explanation = {**(row.explanation or {}), "special_qty": special, "special_orders": _orders_of(conn, p.id, vid)}
    unit = Decimal(str(row.unit_cost_with_recargo))
    conn.execute(update(proposal_lines).where(proposal_lines.c.id == row.id).values(
        qty=new_qty, line_total=unit * new_qty, special_order_qty=special, explanation=explanation))
    _write_group(conn, p.id, row.supplier_id, now)
    version = mark_edited(conn, p, actor, now)
    audit(conn, actor, "proposal.special_order_applied", "proposal", p.id, before={"variant_id": vid, "qty": int(row.qty), "version": p.version},
          after={"variant_id": vid, "qty": new_qty, "special_qty": special, "version": version}, now=now)
    return True


def allocate_on_store(conn: Connection, proposal_id: str, now: datetime, actor: str) -> None:
    """A newly stored proposal covers the open order lines of each variant it buys for, oldest first (research R5, T024)."""
    for row in conn.execute(select(proposal_lines).where(proposal_lines.c.proposal_id == proposal_id, proposal_lines.c.special_order_qty > 0)).all():
        left = int(row.special_order_qty)
        lines = conn.execute(select(special_order_lines).where(special_order_lines.c.variant_id == row.variant_id,
                                                               special_order_lines.c.state.in_((PENDING, IN_PROPOSAL)))
                             .order_by(special_order_lines.c.state_changed_at, special_order_lines.c.id)).all()
        for ln in lines:
            take = min(left, int(ln.qty) - int(ln.ordered_qty))
            if take <= 0:
                break
            conn.execute(insert(special_order_allocations).values(line_id=ln.id, proposal_id=proposal_id, variant_id=row.variant_id, qty=take))
            if ln.state == PENDING:
                conn.execute(update(special_order_lines).where(special_order_lines.c.id == ln.id).values(state=IN_PROPOSAL, state_changed_by=actor, state_changed_at=now))
            left -= take
        conn.execute(update(proposal_lines).where(proposal_lines.c.id == row.id).values(
            explanation={**(row.explanation or {}), "special_orders": _orders_of(conn, proposal_id, row.variant_id)}))

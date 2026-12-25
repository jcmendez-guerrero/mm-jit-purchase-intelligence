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
    special_orders,
    supplier_costs,
    supplier_order_groups,
    suppliers,
)
from proposals.edit import _group_totals, refresh_budget_flags
from proposals.generate import NAMESPACE
from sqlalchemy import delete, insert, select, update
from sqlalchemy.engine import Connection

from special_orders import IN_PROPOSAL, PENDING, held_qty


def lock_proposals(conn: Connection) -> None:
    """People changing orders or live proposals at the same time take turns (T093). Call it first, before anything is read to decide or written to the audit
    chain, which also makes writers wait: with one order for both, neither can wait for the other. SQLite ignores the lock."""
    conn.execute(select(proposals.c.id).where(proposals.c.status != "superseded").order_by(proposals.c.id).with_for_update()).all()


def current_draft(conn: Connection) -> Any:
    return conn.execute(select(proposals).where(proposals.c.status == "draft").order_by(proposals.c.created_at.desc()).limit(1)).first()


def mark_edited(conn: Connection, p: Any, actor: str, now: datetime) -> int:
    """New version, the actor as last editor and in the list of everyone who edited (research R4)."""
    version = p.version + 1
    conn.execute(update(proposals).where(proposals.c.id == p.id).values(
        version=version, last_edited_by=actor, edited_by=sorted(set(p.edited_by or []) | {actor}), updated_at=now))
    return version


def _offer(conn: Connection, product_id: int, supplier_id: str, variant_id: int, rules: Any, now: datetime) -> tuple[Any, Any]:
    """(cost resolution, effective terms) of one supplier for a variant; the terms are None without a cost."""
    from terms.resolve import resolve_effective

    res = resolve_cost(conn, product_id, supplier_id, rules, variant_id, now)
    if res.cost is None:
        return res, None
    c = res.cost
    return res, resolve_effective(conn, supplier_id, variant_id, now, erp={"source": c.source, "lead_time_days": c.lead_time_days, "pack_size": c.pack_size,
                                                                            "min_order_qty": c.min_order_qty})


def best_offer(conn: Connection, variant_id: int, now: datetime) -> tuple[str, Decimal] | None:
    """(supplier, unit cost) for a variant with no draft line: preferred supplier first, then lowest cost. None for an inactive product."""
    ref = conn.execute(select(product_refs).where(product_refs.c.variant_id == variant_id)).first()
    if ref is None or ref.status == "discontinued":
        return None
    active = {r.id for r in conn.execute(select(suppliers.c.id).where(suppliers.c.status == "active", suppliers.c.classification != "non_purchasing")).all()}
    cands = {r.supplier_id for r in conn.execute(select(supplier_costs.c.supplier_id).where(
        supplier_costs.c.product_id == ref.product_id, supplier_costs.c.superseded_by.is_(None),
        (supplier_costs.c.variant_id.is_(None)) | (supplier_costs.c.variant_id == variant_id))).all()} & active
    rules, best = load_rules(conn), None
    for sid in sorted(cands):
        res, eff = _offer(conn, int(ref.product_id), sid, variant_id, rules, now)
        if eff is None or eff.disabled or not res.usable or res.cost.currency != "EUR":
            continue
        key = (not eff.preferred, Decimal(str(res.cost.cost_with_recargo)), sid)
        if best is None or key < best:
            best = key
    return None if best is None else (best[2], best[1])


def _write_group(conn: Connection, proposal_id: str, supplier_id: str, now: datetime) -> None:
    g = _group_totals(conn, proposal_id, supplier_id, now)
    where = (supplier_order_groups.c.proposal_id == proposal_id) & (supplier_order_groups.c.supplier_id == supplier_id)
    if conn.execute(select(supplier_order_groups.c.supplier_id).where(where)).first():
        conn.execute(update(supplier_order_groups).where(where).values(**g, shortfall_options=[]))
    elif g["subtotal"] > 0:
        conn.execute(insert(supplier_order_groups).values(proposal_id=proposal_id, supplier_id=supplier_id, **g, shortfall_options=[]))


def _orders_of(conn: Connection, proposal_id: str, variant_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(select(special_order_lines.c.order_id, special_order_allocations.c.qty, special_orders.c.registered_at).join(
        special_order_lines, special_order_lines.c.id == special_order_allocations.c.line_id).join(
        special_orders, special_orders.c.id == special_order_lines.c.order_id).where(
        special_order_allocations.c.proposal_id == proposal_id, special_order_allocations.c.variant_id == variant_id)
        .order_by(special_orders.c.registered_at, special_order_lines.c.order_id)).all()
    return [{"order_id": r.order_id, "qty": int(r.qty), "registered_at": r.registered_at.isoformat()} for r in rows]


def _covered(conn: Connection, ln: Any, actor: str, now: datetime) -> None:
    """A line whose units are in a proposal: in_proposal, and no longer marked as uncovered once every unit is."""
    values: dict[str, Any] = {}
    if int(ln.ordered_qty) + held_qty(conn).get(ln.id, 0) >= int(ln.qty) and "uncovered" in (ln.flags or []):
        values["flags"] = [f for f in ln.flags if f != "uncovered"]
    if ln.state == PENDING:
        values.update(state=IN_PROPOSAL, state_changed_by=actor, state_changed_at=now)
        audit(conn, actor, "special_order.state_changed", "special_order", ln.order_id, before={"line_id": ln.id, "state": PENDING},
              after={"line_id": ln.id, "state": IN_PROPOSAL}, now=now)
    if values:
        conn.execute(update(special_order_lines).where(special_order_lines.c.id == ln.id).values(**values))


def _line_qty(row: Any, delta: int, pack: int, moq: int) -> tuple[int, dict[str, int], int]:
    """(new quantity, base, units wanted). The base is the quantity before any rounding: the calculated need, or what a buyer or the optimiser set.
    Special units are added to or taken from the base and rounded once, so repeated changes never add up pack roundings."""
    expl, special = row.explanation or {}, int(row.special_order_qty)
    base = expl.get("special_base")
    if not base or base["result"] != int(row.qty):                    # first change, or somebody edited the line since
        need = expl.get("need")
        natural = not row.manual_override and need is not None and (round_up(max(int(need), moq), pack) if need > 0 else 0) == int(row.qty)
        base = {"qty": int(need) if natural else int(row.qty), "special": special}
    now_special = max(special + delta, 0)
    wanted = max(int(base["qty"]) + now_special - int(base["special"]), min(int(base["qty"]), now_special))
    qty = round_up(max(wanted, moq), pack) if wanted > 0 else 0
    return qty, {"qty": int(base["qty"]), "special": int(base["special"]), "result": qty}, wanted


def _set_units(conn: Connection, p: Any, ln: Any, wanted: int, actor: str, now: datetime) -> bool:
    """Make a draft buy exactly ``wanted`` units for one order line. Returns True when the draft changed."""
    where = (special_order_allocations.c.line_id == ln.id) & (special_order_allocations.c.proposal_id == p.id)
    alloc = conn.execute(select(special_order_allocations).where(where)).first()
    delta = wanted - (int(alloc.qty) if alloc else 0)
    if delta == 0:
        return False
    vid = int(alloc.variant_id) if alloc else int(ln.variant_id)
    line_of = select(proposal_lines).where(proposal_lines.c.proposal_id == p.id, proposal_lines.c.variant_id == vid)
    row = conn.execute(line_of).first()
    if row is None:
        offer = best_offer(conn, vid, now) if delta > 0 else None
        if offer is None:
            return False                                       # no supplier or cost: the order stays pending and is listed for the buyer (FR-010)
        sid, cost = offer
        ref = conn.execute(select(product_refs.c.product_id).where(product_refs.c.variant_id == vid)).first()
        conn.execute(insert(proposal_lines).values(
            id=str(uuid.uuid5(NAMESPACE, f"{p.id}:{vid}")), proposal_id=p.id, variant_id=vid, product_id=int(ref.product_id), supplier_id=sid, qty=0,
            unit_cost_with_recargo=cost, line_total=Decimal(0), forecast_or_policy="special_order", safety_stock=None,
            constraints_applied=[], risk="medium", confidence="high",
            explanation={"version": 1, "policy": "special_order", "need": 0, "supplier": {"chosen": sid, "reason": "special_order"}},
            alternatives_compared=[], manual_override=False, topup=False, special_order_qty=0))
        row = conn.execute(line_of).first()
    if alloc and wanted == 0:
        conn.execute(delete(special_order_allocations).where(where))
    elif alloc:
        conn.execute(update(special_order_allocations).where(where).values(qty=wanted))
    else:
        conn.execute(insert(special_order_allocations).values(line_id=ln.id, proposal_id=p.id, variant_id=vid, qty=wanted))
    if wanted:
        _covered(conn, ln, actor, now)
    _add_units(conn, p, row, delta, actor, now)
    return True


def _add_units(conn: Connection, p: Any, row: Any, delta: int, actor: str, now: datetime) -> None:
    """Add special units to a proposal line, or take them away, with its rounding, totals, notices and history."""
    vid = int(row.variant_id)
    _res, eff = _offer(conn, int(row.product_id), row.supplier_id, vid, load_rules(conn), now)
    pack, moq = (eff.pack_multiple or 1, eff.min_qty_units or 0) if eff else (1, 0)
    new_qty, base, units = _line_qty(row, delta, pack, moq)
    special = max(int(row.special_order_qty) + delta, 0)
    explanation = {**(row.explanation or {}), "special_qty": special, "special_orders": _orders_of(conn, p.id, vid), "special_base": base}
    if explanation.get("need") is not None:
        explanation["need"] = max(int(explanation["need"]) + delta, 0)
    constraints = [c for c in row.constraints_applied if c != "pack_multiple"] + (["pack_multiple"] if new_qty > units else [])
    unit = Decimal(str(row.unit_cost_with_recargo))
    conn.execute(update(proposal_lines).where(proposal_lines.c.id == row.id).values(
        qty=new_qty, line_total=unit * new_qty, special_order_qty=special, explanation=explanation, constraints_applied=constraints))
    _write_group(conn, p.id, row.supplier_id, now)
    refresh_budget_flags(conn, conn.execute(select(proposals).where(proposals.c.id == p.id)).one())      # read again: p may be older than the last change
    version = mark_edited(conn, p, actor, now)
    audit(conn, actor, "proposal.special_order_applied", "proposal", p.id, before={"variant_id": vid, "qty": int(row.qty), "version": p.version},
          after={"variant_id": vid, "qty": new_qty, "special_qty": special, "version": version}, now=now)


def apply_line_change(conn: Connection, line_id: str, actor: str, now: datetime) -> bool:
    """Bring a draft in step with one order line (added, quantity changed or cancelled). Returns True when a draft changed.

    The draft that already buys for the line, or else the current one. Units in any other live proposal are not bought again (FR-012).
    """
    lock_proposals(conn)
    p = conn.execute(select(proposals).join(special_order_allocations, special_order_allocations.c.proposal_id == proposals.c.id)
                     .where(special_order_allocations.c.line_id == line_id, proposals.c.status == "draft")).first() or current_draft(conn)
    if p is None:
        return False
    ln = conn.execute(select(special_order_lines, product_refs.c.status).outerjoin(product_refs, product_refs.c.variant_id == special_order_lines.c.variant_id)
                      .where(special_order_lines.c.id == line_id)).first()
    wanted = 0
    if ln.variant_id is not None and ln.status != "discontinued" and ln.state in (PENDING, IN_PROPOSAL):
        wanted = max(int(ln.qty) - int(ln.ordered_qty) - held_qty(conn, exclude=p.id).get(line_id, 0), 0)
    changed = _set_units(conn, p, ln, wanted, actor, now)
    if changed and wanted == 0:
        _back_to_pending(conn, line_id, actor, now)
    return changed


def sync_draft(conn: Connection, proposal_id: str, now: datetime) -> None:
    """A submitted proposal went back to draft: orders registered, changed or cancelled meanwhile now reach it (FR-006). Each change is recorded for
    the person who made it in the order, so that person cannot approve the proposal and whoever returned it still can (FR-009)."""
    rows = conn.execute(select(special_order_lines.c.id, special_orders.c.updated_by).join(special_orders, special_orders.c.id == special_order_lines.c.order_id)
                        .where(special_order_lines.c.state.in_((PENDING, IN_PROPOSAL)) | special_order_lines.c.id.in_(
                            select(special_order_allocations.c.line_id).where(special_order_allocations.c.proposal_id == proposal_id)))
                        .order_by(special_orders.c.registered_at, special_order_lines.c.id)).all()
    for r in rows:
        apply_line_change(conn, r.id, r.updated_by, now)


def allocate_on_store(conn: Connection, proposal_id: str, now: datetime, actor: str) -> None:
    """A newly stored proposal covers the open order lines of each variant it buys for, oldest first (research R5, T024). It takes their units out of
    older drafts, and lines that only a replaced proposal covered go back to pending."""
    _release_superseded(conn, now, actor)
    for row in conn.execute(select(proposal_lines).where(proposal_lines.c.proposal_id == proposal_id, proposal_lines.c.special_order_qty > 0)).all():
        left = int(row.special_order_qty)
        lines = conn.execute(select(special_order_lines).join(special_orders, special_orders.c.id == special_order_lines.c.order_id)
                             .where(special_order_lines.c.variant_id == row.variant_id, special_order_lines.c.state.in_((PENDING, IN_PROPOSAL)))
                             .order_by(special_orders.c.registered_at, special_order_lines.c.id)).all()
        held = held_qty(conn, drafts=False)
        for ln in lines:
            take = min(left, int(ln.qty) - int(ln.ordered_qty) - held.get(ln.id, 0))
            if take <= 0:
                continue
            for old in conn.execute(select(proposals).join(special_order_allocations, special_order_allocations.c.proposal_id == proposals.c.id)
                                    .where(special_order_allocations.c.line_id == ln.id, proposals.c.status == "draft")).all():
                _set_units(conn, old, ln, 0, actor, now)
            conn.execute(insert(special_order_allocations).values(line_id=ln.id, proposal_id=proposal_id, variant_id=row.variant_id, qty=take))
            _covered(conn, ln, actor, now)
            left -= take
        conn.execute(update(proposal_lines).where(proposal_lines.c.id == row.id).values(
            explanation={**(row.explanation or {}), "special_orders": _orders_of(conn, proposal_id, row.variant_id)}))
        if left > 0:                                             # cancelled or lowered while the proposal was calculated: nobody wants them (T111)
            p = conn.execute(select(proposals).where(proposals.c.id == proposal_id)).one()
            _add_units(conn, p, conn.execute(select(proposal_lines).where(proposal_lines.c.id == row.id)).one(), -left, actor, now)


def _release_superseded(conn: Connection, now: datetime, actor: str) -> None:
    gone = conn.execute(select(special_order_allocations.c.line_id, special_order_allocations.c.proposal_id)
                        .join(proposals, proposals.c.id == special_order_allocations.c.proposal_id)
                        .where(proposals.c.status == "superseded", special_order_allocations.c.inbound_order_id.is_(None))).all()
    for g in gone:
        conn.execute(delete(special_order_allocations).where(special_order_allocations.c.line_id == g.line_id, special_order_allocations.c.proposal_id == g.proposal_id))
    for line_id in sorted({g.line_id for g in gone}):
        _back_to_pending(conn, line_id, actor, now)


def _back_to_pending(conn: Connection, line_id: str, actor: str, now: datetime) -> None:
    """A line that no live proposal buys for any more waits for the next one."""
    ln = conn.execute(select(special_order_lines).where(special_order_lines.c.id == line_id)).first()
    if ln.state != IN_PROPOSAL or held_qty(conn).get(line_id, 0) > 0:
        return
    conn.execute(update(special_order_lines).where(special_order_lines.c.id == line_id).values(state=PENDING, state_changed_by=actor, state_changed_at=now))
    audit(conn, actor, "special_order.state_changed", "special_order", ln.order_id, before={"line_id": line_id, "state": IN_PROPOSAL},
          after={"line_id": line_id, "state": PENDING}, now=now)

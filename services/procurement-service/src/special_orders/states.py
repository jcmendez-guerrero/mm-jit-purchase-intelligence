"""Special-order line states after registration (feature 022, US3; data-model.md "Line states", research R5).

Customer data never enters the audit: entries hold order and line ids, states and quantities only.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

from audit.chain import append as audit
from db.tables import product_refs, proposal_lines, special_order_allocations, special_order_lines, special_orders
from mmi_common.paging import PageQuery, paginate
from sqlalchemy import delete, select, update
from sqlalchemy.engine import Connection

from special_orders import (
    CANCELLED,
    FINAL,
    HANDED_OVER,
    IN_PROPOSAL,
    LINE_STATES,
    ORDERED,
    PENDING,
    PENDING_LINK,
    RECEIVED,
    TRANSITIONS,
    SpecialOrderError,
    committed_qty,
    held_qty,
)
from special_orders.draft_sync import apply_line_change, best_offer, lock_proposals
from special_orders.orders import bump, get_order, resolve_sku

OPEN = (PENDING, IN_PROPOSAL)                        # units still to be bought
NOT_CONFIRMED_DAYS = 7                               # how long an approved proposal may wait for its supplier order before the buyer is told
NO_CUSTOMER_DAYS = 30                                # how long units of a cancelled line stay on the buyer's list
SHOWN_CUSTOMER = ("active", "needs_review")          # blocked or deleted names are never listed, searched or filtered (FR-019)


def _line(conn: Connection, order_id: str, line_id: str) -> Any:
    ln = conn.execute(select(special_order_lines).where(special_order_lines.c.id == line_id, special_order_lines.c.order_id == order_id)).first()
    if ln is None:
        raise SpecialOrderError("unknown_special_order", 404)
    return ln


def _move(conn: Connection, ln: Any, state: str, actor: str, now: datetime, **values: Any) -> None:
    if state != ln.state and state not in TRANSITIONS[ln.state]:
        raise SpecialOrderError("special_order_line_locked")
    conn.execute(update(special_order_lines).where(special_order_lines.c.id == ln.id).values(state=state, state_changed_by=actor, state_changed_at=now, **values))
    if state != ln.state:
        audit(conn, actor, "special_order.state_changed", "special_order", ln.order_id, before={"line_id": ln.id, "state": ln.state},
              after={"line_id": ln.id, "state": state}, now=now)
    if "received_qty" in values:                             # also a partial receipt, which does not change the state (FR-023)
        audit(conn, actor, "special_order.received", "special_order", ln.order_id, before={"line_id": ln.id, "received_qty": int(ln.received_qty)},
              after={"line_id": ln.id, "received_qty": int(values["received_qty"])}, now=now)


def close_if_done(conn: Connection, order_id: str, now: datetime) -> bool:
    """The order closes when every line is handed over or cancelled; its customer is blocked then (FR-019)."""
    states = conn.execute(select(special_order_lines.c.state).where(special_order_lines.c.order_id == order_id)).scalars().all()
    if not states or any(s not in FINAL for s in states):
        return False
    o = get_order(conn, order_id)
    if o.closed_at is not None:
        return False
    values: dict[str, Any] = {"closed_at": now}
    if o.customer_state in SHOWN_CUSTOMER:
        values.update(customer_state="blocked", blocked_at=now)
    conn.execute(update(special_orders).where(special_orders.c.id == order_id).values(**values))
    audit(conn, "system", "special_order.closed", "special_order", order_id, after={"customer_blocked": "customer_state" in values}, now=now)
    return True


def link_line(conn: Connection, order_id: str, line_id: str, sku: str, actor: str, now: datetime | None = None) -> None:
    """A buyer or admin gives an uncatalogued line its SKU; the short name is cleared then (FR-004)."""
    now = now or datetime.now(UTC)
    lock_proposals(conn)
    ln = _line(conn, order_id, line_id)
    if ln.state != PENDING_LINK:
        raise SpecialOrderError("special_order_line_locked")
    vid = resolve_sku(conn, sku)
    _move(conn, ln, PENDING, actor, now, variant_id=vid, description=None)
    audit(conn, actor, "special_order.line_linked", "special_order", order_id, after={"line_id": line_id, "variant_id": vid}, now=now)
    apply_line_change(conn, line_id, actor, now)


def on_confirmed(conn: Connection, proposal_id: str, supplier_id: str, inbound_order_id: str, ordered: dict[int, int], actor: str, now: datetime) -> None:
    """A supplier order was confirmed: allocated units it covers become ordered, oldest orders first. Uncovered units go back to pending."""
    rows = conn.execute(select(special_order_allocations, special_order_lines.c.order_id, special_orders.c.registered_at)
                        .join(special_order_lines, special_order_lines.c.id == special_order_allocations.c.line_id)
                        .join(special_orders, special_orders.c.id == special_order_lines.c.order_id)
                        .join(proposal_lines, (proposal_lines.c.proposal_id == special_order_allocations.c.proposal_id)
                              & (proposal_lines.c.variant_id == special_order_allocations.c.variant_id))
                        .where(special_order_allocations.c.proposal_id == proposal_id, proposal_lines.c.supplier_id == supplier_id,
                               special_order_allocations.c.inbound_order_id.is_(None))
                        .order_by(special_orders.c.registered_at, special_order_lines.c.id)).all()
    left = dict(ordered)
    lines = {ln.id: ln for ln in conn.execute(select(special_order_lines).where(special_order_lines.c.id.in_([a.line_id for a in rows]))).all()}
    for a in sorted(rows, key=lambda a: lines[a.line_id].state in FINAL):      # lines cancelled since come last: they never take another order's units
        ln = lines[a.line_id]
        wanted = int(a.qty) if ln.state in FINAL else min(int(a.qty), max(int(ln.qty) - int(ln.ordered_qty), 0))     # lowered since: the rest is normal stock
        take = min(wanted, left.get(int(a.variant_id), 0))
        left[int(a.variant_id)] = left.get(int(a.variant_id), 0) - take
        done = int(ln.ordered_qty) + take
        conn.execute(update(special_order_allocations).where(special_order_allocations.c.line_id == a.line_id,
                                                              special_order_allocations.c.proposal_id == proposal_id)
                     .values(qty=take, inbound_order_id=inbound_order_id))
        if ln.state in FINAL:                                # bought for nobody: normal stock, listed for the buyer as having no customer
            conn.execute(update(special_order_lines).where(special_order_lines.c.id == ln.id).values(ordered_qty=done))
            continue
        if ln.state not in OPEN:                             # lowered to what an earlier supplier order covers: nothing left to buy
            continue
        flags = sorted(set(ln.flags or []) | ({"partly_ordered"} if 0 < done < int(ln.qty) else set()))
        rest = IN_PROPOSAL if held_qty(conn).get(ln.id, 0) > 0 else PENDING       # the rest returns to the next proposal, unless one has it already
        _move(conn, ln, ORDERED if done >= int(ln.qty) else rest, actor, now, ordered_qty=done, flags=flags)


def on_received(conn: Connection, variant_id: int, qty: int, actor: str, now: datetime) -> int:
    """Units received for a variant cover ordered special-order units, oldest orders first. Returns the units left as normal stock."""
    rows = conn.execute(select(special_order_lines).join(special_orders, special_orders.c.id == special_order_lines.c.order_id)
                        .where(special_order_lines.c.variant_id == variant_id, special_order_lines.c.state.not_in(FINAL),
                               special_order_lines.c.ordered_qty > special_order_lines.c.received_qty)
                        .order_by(special_orders.c.registered_at, special_order_lines.c.id)).all()
    left = qty
    for ln in rows:
        take = min(left, int(ln.ordered_qty) - int(ln.received_qty))
        if take <= 0:
            continue
        got = int(ln.received_qty) + take
        _move(conn, ln, RECEIVED if got >= int(ln.qty) else ln.state, actor, now, received_qty=got)
        left -= take
        if left == 0:
            break
    return left


def mark_received(conn: Connection, order_id: str, line_id: str, qty: int, actor: str, now: datetime | None = None) -> None:
    """FR-022: a user marks units received when the receipt could not be matched, up to the units ordered; also for a line ordered in part."""
    from orders.reconcile import receive_by_hand  # reconcile imports this module

    now = now or datetime.now(UTC)
    lock_proposals(conn)
    ln = _line(conn, order_id, line_id)
    on_the_way = int(ln.ordered_qty) - int(ln.received_qty)
    if ln.state not in (*OPEN, ORDERED) or on_the_way <= 0:
        raise SpecialOrderError("special_order_line_locked")
    if not 1 <= qty <= on_the_way:
        raise SpecialOrderError("special_order_invalid_line", 422)
    got = int(ln.received_qty) + qty
    _move(conn, ln, RECEIVED if got >= int(ln.qty) else ln.state, actor, now, received_qty=got)
    receive_by_hand(conn, line_id, int(ln.variant_id), qty, now)


def hand_over(conn: Connection, order_id: str, line_id: str, actor: str, now: datetime | None = None) -> bool:
    """The customer collected the line. Returns True when that closed the order."""
    now = now or datetime.now(UTC)
    lock_proposals(conn)
    ln = _line(conn, order_id, line_id)
    if ln.state != RECEIVED:
        raise SpecialOrderError("special_order_line_locked")
    _move(conn, ln, HANDED_OVER, actor, now, handed_over_qty=int(ln.received_qty))
    return close_if_done(conn, order_id, now)


def cancel(conn: Connection, order_id: str, version: int, actor: str, line_ids: list[str] | None = None, confirm: bool = False,
           now: datetime | None = None) -> int:
    """Cancel some or all open lines. Lines already ordered from a supplier need confirm=True (their units then become normal stock)."""
    now = now or datetime.now(UTC)
    lock_proposals(conn)
    o = get_order(conn, order_id)
    if o.closed_at is not None:                              # closed since the person opened it
        raise SpecialOrderError("special_order_conflict")
    lines = conn.execute(select(special_order_lines).where(special_order_lines.c.order_id == order_id)).all()
    chosen = [ln for ln in lines if ln.state not in FINAL and (line_ids is None or ln.id in line_ids)]
    if line_ids is not None and len(chosen) != len(set(line_ids)):
        raise SpecialOrderError("special_order_line_locked")
    if not confirm and any(int(ln.ordered_qty) > 0 for ln in chosen):
        raise SpecialOrderError("special_order_already_ordered")
    new_version = bump(conn, o, version, actor, now)
    for ln in chosen:
        _move(conn, ln, CANCELLED, actor, now)
        apply_line_change(conn, ln.id, actor, now)            # a line in the draft leaves it
    audit(conn, actor, "special_order.cancelled", "special_order", order_id, after={"lines": [ln.id for ln in chosen], "confirmed": confirm}, now=now)
    close_if_done(conn, order_id, now)
    return new_version


def flag_missing_customer(conn: Connection, customer_ref: int, actor: str, now: datetime | None = None) -> int:
    """Siweb no longer has the contact (deleted or merged there): its open orders ask for a new link (research R9)."""
    now = now or datetime.now(UTC)
    rows = conn.execute(update(special_orders).where(special_orders.c.customer_ref == customer_ref, special_orders.c.customer_state == "active")
                        .values(customer_state="needs_review")).rowcount
    if rows:
        audit(conn, actor, "special_order.customer_missing", "special_order", "-", after={"customer_ref": customer_ref, "orders": rows}, now=now)
    return int(rows)


def _in_state(order: dict[str, Any], state: str | None) -> bool:
    return not state or any(ln["state"] == state for ln in order["lines"])


def _search_text(order: dict[str, Any]) -> list[str]:
    """SKU, product and customer; the customer of a blocked or deleted record is already absent from the summary, so no search or count can find it (rule 7b)."""
    return [x for x in (*(ln[f] for ln in order["lines"] for f in ("sku", "product_name", "description")), order["customer_name"]) if x]


def list_orders(conn: Connection, today: date, state: str | None = None, q: str | None = None, page: int = 1, size: int = 50) -> dict[str, Any]:
    """FR-020 and FR-024: summaries with filters, search by SKU, product or open customer, and the overdue and waiting flags."""
    needle = (q or "").strip().lower()
    out = [o for o in _summaries(conn, today) if _in_state(o, state) and (not needle or any(needle in x.lower() for x in _search_text(o)))]
    start = (max(page, 1) - 1) * size
    return {"orders": out[start:start + size], "total": len(out), "page": max(page, 1)}


def page_orders(conn: Connection, today: date, state: str | None, query: PageQuery) -> dict[str, Any]:
    """``list_orders`` with sort and page information (feature 023). An order is as advanced as its least advanced line."""
    rows, info = paginate(
        _summaries(conn, today), query, key=lambda o: o["id"], search=_search_text, keep=lambda o: _in_state(o, state),
        sorts={"registered": lambda o: datetime.fromisoformat(o["registered_at"]), "needed": lambda o: o["date_needed"],
               "state": lambda o: min((LINE_STATES.index(ln["state"]) for ln in o["lines"]), default=None)})
    return {"orders": rows, "total": info["total"], "page": info["page"], "page_info": info}


def _summaries(conn: Connection, today: date) -> list[dict[str, Any]]:
    lines = conn.execute(select(special_order_lines, product_refs.c.sku, product_refs.c.name)
                         .outerjoin(product_refs, product_refs.c.variant_id == special_order_lines.c.variant_id)).all()
    by_order: dict[str, list[Any]] = defaultdict(list)
    for ln in lines:
        by_order[ln.order_id].append(ln)
    out = []
    for o in conn.execute(select(special_orders).order_by(special_orders.c.registered_at.desc(), special_orders.c.id)).all():
        ls = by_order.get(o.id, [])
        shown = o.customer_state in SHOWN_CUSTOMER
        waiting = [ln for ln in ls if ln.state == RECEIVED]
        days_waiting = max((today - _as_date(ln.state_changed_at)).days for ln in waiting) if waiting else None
        out.append({
            "id": o.id, "version": int(o.version), "registered_at": o.registered_at.isoformat(), "date_needed": o.date_needed.isoformat() if o.date_needed else None,
            "customer_name": o.customer_name if shown else None, "customer_state": o.customer_state, "closed_at": o.closed_at.isoformat() if o.closed_at else None,
            "overdue": o.closed_at is None and o.date_needed is not None and o.date_needed < today,
            "waiting_for_collection": bool(waiting), "days_waiting": days_waiting,
            "lines": [{"id": ln.id, "sku": ln.sku, "product_name": ln.name, "description": ln.description, "qty": int(ln.qty), "state": ln.state} for ln in ls],
        })
    return out


def _as_date(ts: datetime) -> date:
    return (ts if ts.tzinfo else ts.replace(tzinfo=UTC)).astimezone(UTC).date()




def _allocated_newest_first(conn: Connection, proposal_id: str, variant_id: int) -> list[Any]:
    """Orders cancelled since the submission come first: they never keep units an open order needs."""
    rows = conn.execute(select(special_order_allocations, special_order_lines.c.order_id, special_order_lines.c.state, special_orders.c.registered_at).join(
        special_order_lines, special_order_lines.c.id == special_order_allocations.c.line_id).join(
        special_orders, special_orders.c.id == special_order_lines.c.order_id).where(
        special_order_allocations.c.proposal_id == proposal_id, special_order_allocations.c.variant_id == variant_id,
        special_order_allocations.c.inbound_order_id.is_(None)).order_by(special_orders.c.registered_at.desc(), special_order_lines.c.id.desc())).all()
    return sorted(rows, key=lambda a: a.state not in FINAL)


def uncovered(conn: Connection, proposal_id: str, variant_id: int, line_qty: int) -> list[dict[str, Any]]:
    """FR-011: the orders a line no longer covers after a reduction, newest first (they lose their units first)."""
    rows = _allocated_newest_first(conn, proposal_id, variant_id)
    short = sum(int(a.qty) for a in rows) - max(line_qty, 0)
    out: list[dict[str, Any]] = []
    for a in rows:
        if short <= 0:
            break
        take = min(short, int(a.qty))
        out.append({"order_id": a.order_id, "line_id": a.line_id, "qty": take, "registered_at": a.registered_at.isoformat()})
        short -= take
    return out


def release_uncovered(conn: Connection, proposal_id: str, actor: str, now: datetime) -> int:
    """At approval, units a reduced line no longer covers go back to pending, newest orders first (FR-011). Returns the units released."""
    released = 0
    for row in conn.execute(select(proposal_lines).where(proposal_lines.c.proposal_id == proposal_id, proposal_lines.c.special_order_qty > 0)).all():
        for u in uncovered(conn, proposal_id, int(row.variant_id), int(row.qty)):
            a = conn.execute(select(special_order_allocations).where(special_order_allocations.c.line_id == u["line_id"],
                                                                      special_order_allocations.c.proposal_id == proposal_id)).first()
            where = (special_order_allocations.c.line_id == u["line_id"]) & (special_order_allocations.c.proposal_id == proposal_id)
            ln = conn.execute(select(special_order_lines).where(special_order_lines.c.id == u["line_id"])).first()
            whole = int(a.qty) == u["qty"]
            if whole:
                conn.execute(delete(special_order_allocations).where(where))
            else:
                conn.execute(update(special_order_allocations).where(where).values(qty=int(a.qty) - u["qty"]))
            if ln.state in OPEN:                                     # cancelled, or lowered to what was already ordered: it needs no more units
                _move(conn, ln, PENDING if whole else ln.state, actor, now, flags=sorted(set(ln.flags or []) | {"uncovered"}))
            released += u["qty"]
        if released:
            conn.execute(update(proposal_lines).where(proposal_lines.c.id == row.id).values(special_order_qty=min(int(row.special_order_qty), int(row.qty))))
    if released:
        audit(conn, actor, "special_order.uncovered_released", "proposal", proposal_id, after={"units": released}, now=now)
    return released


def attention(conn: Connection, now: datetime | None = None) -> list[dict[str, Any]]:
    """FR-010, FR-011 and US3/AC5: lines the buyer must act on, with the units concerned and the reason; no customer data."""
    now = now or datetime.now(UTC)
    rows = conn.execute(select(special_order_lines, product_refs.c.sku, product_refs.c.name, product_refs.c.status)
                        .join(special_orders, special_orders.c.id == special_order_lines.c.order_id)
                        .outerjoin(product_refs, product_refs.c.variant_id == special_order_lines.c.variant_id)
                        .where(special_order_lines.c.state.in_((PENDING, PENDING_LINK, IN_PROPOSAL, CANCELLED)))
                        .order_by(special_orders.c.registered_at, special_order_lines.c.id)).all()
    held, on_the_way = held_qty(conn), held_qty(conn, drafts=False)
    late = committed_qty(conn, approved_before=now - timedelta(days=NOT_CONFIRMED_DAYS))
    out, offers = [], {}
    for r in rows:
        reason, qty = None, int(r.qty) - int(r.ordered_qty)
        if r.state == CANCELLED:
            changed = r.state_changed_at if r.state_changed_at.tzinfo else r.state_changed_at.replace(tzinfo=UTC)
            qty = int(r.ordered_qty) + on_the_way.get(r.id, 0)
            reason = "no_customer" if qty > 0 and now - changed <= timedelta(days=NO_CUSTOMER_DAYS) else None
        elif r.state == PENDING_LINK:
            reason = "pending_link"
        elif r.status == "discontinued":
            reason = "product_inactive"
        elif r.state == IN_PROPOSAL:
            qty -= held.get(r.id, 0)
            reason = "uncovered" if qty > 0 else None
        else:
            vid = int(r.variant_id)
            if vid not in offers:
                offers[vid] = best_offer(conn, vid, now)
            reason = "no_supplier_or_cost" if offers[vid] is None else ("uncovered" if "uncovered" in (r.flags or []) else None)
        if reason:
            out.append({"order_id": r.order_id, "line_id": r.id, "sku": r.sku, "product_name": r.name, "qty": qty, "reason": reason})
        if r.state in OPEN and late.get(r.id, 0) > 0:                # approved, and never confirmed with the supplier: they would not be proposed again
            out.append({"order_id": r.order_id, "line_id": r.id, "sku": r.sku, "product_name": r.name, "qty": late[r.id], "reason": "not_confirmed"})
    return out

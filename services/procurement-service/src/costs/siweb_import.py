"""T076: ingest supplier-cost rows read from the ERP.

The ERP cost already includes recargo. ``supplier_cif`` is not accepted at all. A row with no cost (null or zero) is
recorded as an ERP link without a cost: that is the case in which the buyer's entry may later be written back (FR-040a).
The import time is the verification time. An unchanged cost refreshes that time without creating a version.
Feature 022: the supplier's reference and preferred mark are stored on the link; an absent lead time or minimum keeps the value
already held (the buyer's); a supplier no longer listed for a product the ERP read successfully is marked removed, keeps its costs and
opens one ``link_removed`` review item, and the mark clears if it returns.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from db.tables import erp_supplier_links, product_refs, suppliers
from sqlalchemy import insert, select, update
from sqlalchemy.engine import Connection
from suppliers.dedupe import name_key
from suppliers.service import review_once

from costs.directory import SqlProductDirectory
from costs.recargo import RecargoTable, UnknownVatError, net_from_gross
from costs.rules import CostRules
from costs.store import NewCost, add_version, current, refresh_erp_verification
from costs.writes import relink_pending

SOURCE = "siweb_product_supplier"
ACTOR = "siweb-import"


@dataclass
class ImportSummary:
    new_versions: int = 0
    unchanged: int = 0
    no_cost: int = 0
    jumps: int = 0
    removed: int = 0


def get_or_create_supplier(conn: Connection, contact_id: int, name: str | None) -> str:
    row = conn.execute(select(suppliers.c.id, suppliers.c.name).where(suppliers.c.external_contact_id == contact_id)).first()
    if row:
        if name and row.name != name:
            conn.execute(update(suppliers).where(suppliers.c.id == row.id).values(name=name, name_key=name_key(name)))
        return str(row.id)
    sid = str(uuid.uuid4())
    shown = name or f"Proveedor {contact_id}"
    conn.execute(insert(suppliers).values(id=sid, external_contact_id=contact_id, name=shown, name_key=name_key(shown), origin="erp", erp_link_state="linked",
                                          classification="purchasing"))
    return sid


def import_supplier_rows(conn: Connection, rows: Iterable[dict[str, Any]], rules: CostRules, table: RecargoTable, now: datetime | None = None,
                         products_read: Iterable[int] | None = None) -> ImportSummary:
    """``rows`` use the connector's normalised shape: product_id, contact_id, supplier_name, purchase_cost (EUR, Decimal), supplier_reference,
    is_preferred, lead_time_days, min_order_qty. ``products_read``: products whose supplier list the ERP answered in full."""
    now = now or datetime.now(UTC)
    directory = SqlProductDirectory(conn)
    out = ImportSummary()
    seen: set[tuple[int, str]] = set()
    for r in rows:
        sid = get_or_create_supplier(conn, int(r["contact_id"]), r.get("supplier_name"))
        pid = int(r["product_id"])
        seen.add((pid, sid))
        details = {"supplier_reference": r.get("supplier_reference"), "is_preferred": bool(r.get("is_preferred")), "removed_at": None,
                   **{k: r[k] for k in ("lead_time_days", "min_order_qty") if r.get(k) is not None}}
        cost: Decimal | None = r.get("purchase_cost")
        has_cost = cost is not None and cost > 0
        if cost is None:
            cost = Decimal(0)
        link = conn.execute(select(erp_supplier_links).where(erp_supplier_links.c.product_id == pid, erp_supplier_links.c.supplier_id == sid)).first()
        if link is None:
            conn.execute(insert(erp_supplier_links).values(product_id=pid, supplier_id=sid, has_cost=has_cost, last_seen_at=now, **details))
            relink_pending(conn, pid, sid, now)     # a parked pending_link request becomes reviewable again
        else:
            conn.execute(update(erp_supplier_links).where(erp_supplier_links.c.product_id == pid, erp_supplier_links.c.supplier_id == sid)
                         .values(has_cost=has_cost, last_seen_at=now, **details))
            if link.removed_at is not None:
                relink_pending(conn, pid, sid, now)  # the supplier is back: a request parked while it was missing is reviewable again
        if not has_cost:
            out.no_cost += 1
            continue
        existing = current(conn, pid, sid, None)
        lead, minimum = (_first(r.get(k), getattr(existing, k, None), getattr(link, k, None)) for k in ("lead_time_days", "min_order_qty"))
        same = (existing is not None and existing.source == SOURCE and Decimal(str(existing.cost_with_recargo)) == cost
                and existing.lead_time_days == lead and existing.min_order_qty == minimum)
        if same:
            refresh_erp_verification(conn, existing.id, now)
            out.unchanged += 1
            continue
        vat = directory.vat_for_product(pid)
        net = rate = None
        if vat is not None:
            try:
                pct = table.rate_for(vat)
                net, rate = net_from_gross(cost, pct), pct / 100
            except UnknownVatError:
                pass
        created = add_version(conn, NewCost(
            product_id=pid, supplier_id=sid, cost_with_recargo=cost, source=SOURCE, actor=ACTOR, cost_net=net, recargo_rate=rate,
            entered_includes_recargo=True, vat_rate_used=vat, lead_time_days=lead, min_order_qty=minimum,
            currency=r.get("currency") or "EUR"), rules, now, verified_at=now)
        out.new_versions += 1
        out.jumps += bool(created.jump_flag)
    out.removed = _mark_removed(conn, set(products_read or ()), seen, now)
    return out


def _first(*values: int | None) -> int | None:
    return next((v for v in values if v is not None), None)


def _mark_removed(conn: Connection, read: set[int], seen: set[tuple[int, str]], now: datetime) -> int:
    if not read:
        return 0
    gone = [x for x in conn.execute(select(erp_supplier_links).where(erp_supplier_links.c.product_id.in_(read), erp_supplier_links.c.removed_at.is_(None))).all()
            if (x.product_id, x.supplier_id) not in seen]
    for x in gone:
        conn.execute(update(erp_supplier_links).where(erp_supplier_links.c.product_id == x.product_id, erp_supplier_links.c.supplier_id == x.supplier_id)
                     .values(removed_at=now))
        sku = conn.execute(select(product_refs.c.sku).where(product_refs.c.product_id == x.product_id).order_by(product_refs.c.variant_id).limit(1)).scalar()
        review_once(conn, "link_removed", x.supplier_id, f"Producto {(sku or '')[:60]}", now)
    return len(gone)

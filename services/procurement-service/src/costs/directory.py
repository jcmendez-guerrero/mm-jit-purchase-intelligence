"""Product reference data held by procurement: variant -> product and the product's VAT rate.

Effective rate (feature 022): the buyer's; else the ERP's when all the product's variants agree; else none. ``vat_rate`` holds the
effective rate and ``vat_source`` says whose it is; ``erp_vat_rate`` keeps what the ERP last sent for each variant.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from db.tables import product_refs, supplier_costs
from sqlalchemy import func, insert, select, update
from sqlalchemy.engine import Connection
from suppliers.service import review_once

LOCAL_ID_FLOOR = 9_000_000          # ids assigned by the local export loader (research R1); they never exist in the ERP


def is_local_id(value: int | None) -> bool:
    return value is not None and int(value) >= LOCAL_ID_FLOOR


@dataclass(frozen=True)
class ProductRef:
    variant_id: int
    product_id: int
    vat_rate: Decimal | None


def _dec(value: Any) -> Decimal | None:
    try:
        return None if value is None else Decimal(str(value))
    except InvalidOperation:
        return None


class SqlProductDirectory:
    def __init__(self, conn: Connection) -> None:
        self.conn = conn

    def by_variant(self, variant_id: int) -> ProductRef | None:
        r = self.conn.execute(select(product_refs).where(product_refs.c.variant_id == variant_id)).first()
        return ProductRef(r.variant_id, r.product_id, _dec(r.vat_rate)) if r else None

    def erp_ids_for_sku(self, sku: str) -> tuple[int, int] | None:
        """(product_id, variant_id) the ERP knows for this SKU, or None when only a locally assigned id exists (the write stays pending)."""
        r = self.conn.execute(select(product_refs).where(func.lower(product_refs.c.sku) == sku.strip().lower()).order_by(product_refs.c.variant_id).limit(1)).first()
        if r is None or is_local_id(r.product_id) or is_local_id(r.variant_id):
            return None
        return int(r.product_id), int(r.variant_id)

    def vat_for_product(self, product_id: int) -> Decimal | None:
        r = self.conn.execute(select(product_refs.c.vat_rate).where(product_refs.c.product_id == product_id, product_refs.c.vat_rate.is_not(None)).limit(1)).first()
        return None if r is None else Decimal(str(r.vat_rate))

    def erp_vat(self, product_id: int) -> tuple[Decimal | None, bool]:
        """(the ERP rate when all variants that have one agree, whether they disagree)."""
        rates = {Decimal(str(r)) for r in self.conn.execute(select(product_refs.c.erp_vat_rate).where(
            product_refs.c.product_id == product_id, product_refs.c.erp_vat_rate.is_not(None))).scalars()}
        return (next(iter(rates)) if len(rates) == 1 else None), len(rates) > 1

    def set_vat(self, product_id: int, vat_rate: Decimal | None) -> int:
        """The buyer's rate; clearing it returns to the ERP's rate when there is one."""
        if vat_rate is None:
            vat_rate, source = self.erp_vat(product_id)[0], "erp"
        else:
            source = "buyer"
        res = self.conn.execute(update(product_refs).where(product_refs.c.product_id == product_id).values(
            vat_rate=vat_rate, vat_source=source if vat_rate is not None else None))
        return int(res.rowcount)


def apply_erp_vat(conn: Connection, details: Iterable[dict[str, Any]], rules: Any, table: Any, now: datetime) -> None:
    """``variant_details`` of a lots sync: store each variant's ERP rate, then settle each product's effective rate."""
    directory = SqlProductDirectory(conn)
    touched: dict[int, str | None] = {}
    for d in details:
        if d.get("product_id") is None or d.get("variant_id") is None:
            continue
        vid, pid = int(d["variant_id"]), int(d["product_id"])
        values: dict[str, Any] = {"product_id": pid}
        rate = _dec(d.get("price_tax_rate"))
        if rate is not None:                                    # an absent rate keeps the last one the ERP sent
            values["erp_vat_rate"] = rate
        if conn.execute(select(product_refs.c.variant_id).where(product_refs.c.variant_id == vid)).first() is None:
            conn.execute(insert(product_refs).values(variant_id=vid, sku=d.get("sku"), name=d.get("name"), **values))
        else:
            conn.execute(update(product_refs).where(product_refs.c.variant_id == vid).values(**values))
        touched.setdefault(pid, d.get("sku"))
    for pid, sku in touched.items():
        detail = f"Producto {(sku or '')[:60]}"
        agreed, conflict = directory.erp_vat(pid)
        buyer = conn.execute(select(product_refs.c.vat_rate).where(product_refs.c.product_id == pid, product_refs.c.vat_source == "buyer",
                                                                   product_refs.c.vat_rate.is_not(None)).limit(1)).scalar()
        if conflict:
            review_once(conn, "vat_conflict", None, detail, now)
        if buyer is not None:
            if agreed is not None and Decimal(str(buyer)) != agreed:
                review_once(conn, "vat_differs", None, detail, now)
            continue
        before = directory.vat_for_product(pid)
        conn.execute(update(product_refs).where(product_refs.c.product_id == pid).values(vat_rate=agreed, vat_source="erp" if agreed is not None else None))
        if before is None and agreed is not None:
            _revise_costs_without_rate(conn, pid, agreed, rules, table, now)


def _revise_costs_without_rate(conn: Connection, product_id: int, vat: Decimal, rules: Any, table: Any, now: datetime) -> None:
    """A current ERP cost stored without a rate gets a new version with the net cost, once the rate is known.

    shortcut: buyer-entered costs without a rate are left alone (a new version would record the job as their verifier); revise them
    when buyers report missing net costs.
    """
    from costs.recargo import UnknownVatError, net_from_gross
    from costs.store import NewCost, add_version

    try:
        pct = table.rate_for(vat)
    except UnknownVatError:
        return
    rows = conn.execute(select(supplier_costs).where(supplier_costs.c.product_id == product_id, supplier_costs.c.superseded_by.is_(None),
                                                     supplier_costs.c.vat_rate_used.is_(None), supplier_costs.c.source == "siweb_product_supplier")).all()
    for r in rows:
        gross = Decimal(str(r.cost_with_recargo))
        new = NewCost(product_id=r.product_id, supplier_id=r.supplier_id, cost_with_recargo=gross, source=r.source, actor="erp-vat", variant_id=r.variant_id,
                      cost_net=net_from_gross(gross, pct), recargo_rate=pct / 100, vat_rate_used=vat, pack_size=r.pack_size,
                      lead_time_days=r.lead_time_days, min_order_qty=r.min_order_qty, currency=r.currency)
        add_version(conn, new, rules, now, verified_at=r.verified_at)

"""T048: product-supplier links, keyed by SKU for people (FR-015, FR-016, FR-040).

A link is a supplier offer: an immutable cost version with its source and verification time (the existing cost rules apply).
ERP ids are resolved from the SKU here and only inside the platform; nothing in this module sends anything to the ERP, so a
supplier without an ERP counterpart simply reports ``pending_link``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from audit.chain import append as audit
from costs.directory import SqlProductDirectory
from costs.recargo import RecargoTable, UnknownVatError, gross_from_net, net_from_gross
from costs.rules import CostRules
from costs.store import CostError, NewCost, add_version, current
from db.tables import erp_supplier_links, product_refs, supplier_costs, suppliers
from fx.rates import Rate, convert, latest_rate, rate_state
from sku_labels import refs_by_product
from sqlalchemy import func, select, update
from sqlalchemy.engine import Connection, Row

from suppliers.dedupe import name_key
from suppliers.export_costs import get_export_cost
from suppliers.service import SupplierError, get_supplier, review_once

LINK_SOURCES = ("manual", "inventory_export")


class LinkError(Exception):
    def __init__(self, code: str, message: str = "", field: str | None = None) -> None:
        super().__init__(message or code)
        self.code, self.field = code, field


@dataclass(frozen=True)
class LinkInput:
    cost: Decimal | None = None
    includes_recargo: bool = True
    source: str = "manual"
    pack_size: int | None = None
    min_qty: int | None = None


@dataclass
class LinkResult:
    cost: Row[Any]
    erp_link: str
    write_case: str | None
    warnings: list[str] = field(default_factory=list)


def resolve_sku(conn: Connection, sku: str, refresh: Callable[[], None] | None = None) -> Row[Any]:
    """The variant and product behind a SKU. ``refresh`` (optional) reloads the product references once when the SKU is not known yet."""
    key = (sku or "").strip().lower()
    if not key:
        raise LinkError("link_sku_unknown", field="sku")
    for attempt in (0, 1):
        row = conn.execute(select(product_refs).where(func.lower(product_refs.c.sku) == key).order_by(product_refs.c.variant_id).limit(1)).first()
        if row is not None:
            return row
        if attempt == 0 and refresh is not None:
            refresh()
        else:
            break
    raise LinkError("link_sku_unknown", field="sku")


def _erp_links(conn: Connection, supplier_id: str, product_id: int | None = None) -> dict[int, bool]:
    """Product -> whether the ERP has a cost, for the links in force: a removed link counts as no link."""
    x = erp_supplier_links.c
    q = select(x.product_id, x.has_cost).where(x.supplier_id == supplier_id, x.removed_at.is_(None))
    return {int(r.product_id): bool(r.has_cost) for r in conn.execute(q if product_id is None else q.where(x.product_id == product_id)).all()}


def _erp_state(supplier: Row[Any], erp_links: dict[int, bool], product_id: int) -> tuple[str, str | None]:
    if supplier.external_contact_id is None or supplier.erp_link_state == "unverified":
        return "no_link", "pending_link"                       # nothing is sent to the ERP; the buyer creates the link there
    if product_id not in erp_links:
        return "no_link", "pending_link"
    if not erp_links[product_id]:
        return "link_without_cost", "missing_cost"
    return "link_with_cost", None


def put_link(conn: Connection, supplier_id: str, sku: str, data: LinkInput, actor: str, rules: CostRules, table: RecargoTable, *,
             now: datetime | None = None, refresh: Callable[[], None] | None = None) -> LinkResult:
    supplier = get_supplier(conn, supplier_id)
    if supplier.status != "active":
        raise LinkError("supplier_deactivated")
    if supplier.currency != "EUR":
        raise LinkError("link_currency_mismatch", field="currency")
    ref = resolve_sku(conn, sku, refresh)
    pid = int(ref.product_id)
    directory = SqlProductDirectory(conn)
    vat = directory.vat_for_product(pid)
    amount, includes, source = data.cost, data.includes_recargo, data.source
    if source not in LINK_SOURCES:
        raise LinkError("link_cost_invalid", field="source")
    if amount is None:
        export = get_export_cost(conn, ref.sku or sku)
        if export is None or export["export_cost"] is None:
            raise LinkError("link_cost_invalid", field="cost")
        amount, includes, source = Decimal(str(export["export_cost"])), False, "inventory_export"
        if vat is None and export["tax_rate"] is not None:
            vat = Decimal(str(export["tax_rate"]))
    if amount < 0:
        raise LinkError("link_cost_invalid", field="cost")
    net = rate = None
    gross = amount
    try:
        pct = table.rate_for(vat)
        rate = pct / 100
        if includes:
            net = net_from_gross(amount, pct)
        else:
            net, gross = amount, gross_from_net(amount, pct)
    except UnknownVatError as exc:
        if not includes:
            raise LinkError("vat_unknown", field="cost") from exc
    now = now or datetime.now(UTC)
    try:
        row = add_version(conn, NewCost(product_id=pid, supplier_id=supplier_id, cost_with_recargo=gross, source=source, actor=actor, cost_net=net,
                                        recargo_rate=rate, entered_includes_recargo=includes, vat_rate_used=vat, pack_size=data.pack_size,
                                        min_order_qty=data.min_qty, currency=supplier.currency), rules, now)
    except CostError as exc:
        raise LinkError("link_cost_invalid", str(exc), field="cost") from exc
    erp, case = _erp_state(supplier, _erp_links(conn, supplier_id, pid), pid)
    audit(conn, actor, "supplier.link_saved", "supplier_link", f"{supplier_id}:{ref.sku}"[:60],
          after={"source": source, "version": int(row.version), "erp_link": erp}, now=now)
    return LinkResult(row, erp, case, ["abnormal_jump"] if row.jump_flag else [])


def remove_link(conn: Connection, supplier_id: str, sku: str, actor: str, *, now: datetime | None = None) -> None:
    ref = resolve_sku(conn, sku)
    cost = current(conn, int(ref.product_id), supplier_id, None)
    if cost is None:
        raise LinkError("link_not_found")
    conn.execute(update(supplier_costs).where(supplier_costs.c.id == cost.id).values(superseded_by="removed"))    # history stays, the offer ends
    audit(conn, actor, "supplier.link_removed", "supplier_link", f"{supplier_id}:{ref.sku}"[:60], before={"version": int(cost.version)}, now=now)


def links_without_cost(conn: Connection, *, supplier_id: str | None = None, product_id: int | None = None) -> list[Row[Any]]:
    """ERP links in force that have no cost there and no current cost here (feature 022): shown with the cost missing, never left out."""
    x = erp_supplier_links.c
    has_current = select(supplier_costs.c.id).where(supplier_costs.c.product_id == x.product_id, supplier_costs.c.supplier_id == x.supplier_id,
                                                    supplier_costs.c.superseded_by.is_(None)).exists()
    q = select(erp_supplier_links).where(x.has_cost.is_(False), x.removed_at.is_(None), ~has_current).order_by(x.product_id, x.supplier_id)
    if supplier_id is not None:
        q = q.where(x.supplier_id == supplier_id)
    if product_id is not None:
        q = q.where(x.product_id == product_id)
    return list(conn.execute(q).all())


def list_links(conn: Connection, supplier_id: str, today: date | None = None) -> list[dict[str, Any]]:
    return [row for _key, row in keyed_links(conn, supplier_id, today)]


def keyed_links(conn: Connection, supplier_id: str, today: date | None = None) -> list[tuple[str, dict[str, Any]]]:
    """The products of a supplier, each with an internal key for ordering that is never returned. A fixed number of queries, whatever the number of products."""
    try:
        supplier = get_supplier(conn, supplier_id)
    except SupplierError:
        return []
    today = today or datetime.now(UTC).date()
    costs = conn.execute(select(supplier_costs).where(supplier_costs.c.supplier_id == supplier_id, supplier_costs.c.superseded_by.is_(None))
                         .order_by(supplier_costs.c.product_id, supplier_costs.c.variant_id)).all()
    missing = links_without_cost(conn, supplier_id=supplier_id)
    refs = refs_by_product(conn, (int(r.product_id) for r in (*costs, *missing)))
    erp_links, erp_costs = _erp_links(conn, supplier_id), _erp_costs(conn, supplier_id)
    rates = {c: latest_rate(conn, c, today) for c in {r.currency for r in costs} - {"EUR"}}

    def label(product_id: int) -> dict[str, Any]:
        ref = refs.get(product_id, [None])[0]
        return {"sku": None if ref is None else ref.sku, "name": None if ref is None else ref.name, "product_id": product_id}

    out = []
    for c in costs:
        pid = int(c.product_id)
        out.append((str(c.id), {**label(pid), "cost": str(Decimal(str(c.cost_with_recargo)).quantize(Decimal("0.0001"))), "currency": c.currency, "cost_source": c.source,
                    "includes_recargo": bool(c.entered_includes_recargo), "pack_size": c.pack_size, "min_qty": c.min_order_qty,
                    "verified_at": (c.verified_at if c.verified_at.tzinfo else c.verified_at.replace(tzinfo=UTC)).isoformat(), "erp_link": _erp_state(supplier, erp_links, pid)[0],
                    "created_by": c.created_by, **_erp_comparison(c, erp_costs.get(pid)), **_fx_view(c, rates.get(c.currency), today)}))
    for x in missing:
        pid = int(x.product_id)
        out.append((f"link:{pid}", {**label(pid), "cost": None,
                    "currency": supplier.currency, "cost_source": _ERP_COST_SOURCE, "includes_recargo": True, "pack_size": None, "min_qty": x.min_order_qty,
                    "verified_at": None, "erp_link": _erp_state(supplier, erp_links, pid)[0], "created_by": None}))
    return out


def _fx_view(cost: Row[Any], rate: Rate | None, today: date) -> dict[str, Any]:
    """MMI-6 FR-035: a cost quoted in another currency shows its euro equivalent, the rate used and the day it was published, or why there is none."""
    view: dict[str, Any] = {"fx_state": None, "eur_equivalent": None, "fx_rate": None, "fx_date": None}
    if cost.currency == "EUR":
        return view
    state = rate_state(rate, today)
    view["fx_state"] = state
    if rate is not None:
        view["fx_rate"], view["fx_date"] = format(rate.eur_per_unit.normalize(), "f"), rate.published_on.isoformat()
        if state == "ok":
            view["eur_equivalent"] = str(convert(Decimal(str(cost.cost_with_recargo)), rate))
    return view


_ERP_COST_SOURCE = "siweb_product_supplier"


def _erp_costs(conn: Connection, supplier_id: str) -> dict[int, Row[Any]]:
    """The latest product-level cost the ERP sent, by product."""
    x = supplier_costs.c
    return {int(r.product_id): r for r in conn.execute(select(supplier_costs).where(x.supplier_id == supplier_id, x.variant_id.is_(None), x.source == _ERP_COST_SOURCE)
                                                       .order_by(x.version)).all()}


def _erp_comparison(current_cost: Row[Any], erp: Row[Any] | None) -> dict[str, Any]:
    """MMI-6 FR-016: when the current cost is not the ERP's own, show the latest ERP cost beside it and the difference. Nothing is changed or hidden."""
    none: dict[str, Any] = {"erp_cost": None, "erp_verified_at": None, "cost_difference": None, "cost_difference_pct": None}
    if current_cost.source == _ERP_COST_SOURCE or erp is None:
        return none
    mine, theirs = Decimal(str(current_cost.cost_with_recargo)), Decimal(str(erp.cost_with_recargo))
    pct = None if theirs == 0 else ((mine - theirs) / theirs * 100).quantize(Decimal("0.1"))
    return {"erp_cost": str(theirs.quantize(Decimal("0.0001"))), "erp_verified_at": (erp.verified_at if erp.verified_at.tzinfo else erp.verified_at.replace(tzinfo=UTC)).isoformat(),
            "cost_difference": str((mine - theirs).quantize(Decimal("0.0001"))), "cost_difference_pct": None if pct is None else str(pct)}


def _review_once(conn: Connection, kind: str, supplier_id: str | None, detail: str, now: datetime) -> None:
    review_once(conn, kind, supplier_id, detail, now, per_supplier=False)       # these kinds are unique per product, whatever the supplier


def auto_link(conn: Connection, rows: list[dict[str, str]], actor: str, rules: CostRules, table: RecargoTable, *, now: datetime | None = None,
              refresh: Callable[[], None] | None = None) -> dict[str, int]:
    """FR-033: link a product to the supplier named in the inventory export only when exactly one active purchasing supplier has that name
    (ignoring case, accents and punctuation). Everything else is listed for review; nothing is guessed."""
    now = now or datetime.now(UTC)
    out = {"linked": 0, "existing": 0, "no_match": 0, "ambiguous": 0, "inactive": 0, "sku_unknown": 0, "no_cost": 0}
    by_key: dict[str, list[Row[Any]]] = {}
    for s in conn.execute(select(suppliers).where(suppliers.c.merged_into.is_(None))).all():
        by_key.setdefault(name_key(s.name), []).append(s)
    for r in rows:
        sku, name = (r.get("sku") or "").strip(), (r.get("supplier_name") or "").strip()
        if not sku or not name:
            continue
        candidates = by_key.get(name_key(name), [])
        usable = [s for s in candidates if s.status == "active" and s.classification != "non_purchasing"]
        detail = f"Producto {sku[:60]}"
        if len(usable) > 1:
            out["ambiguous"] += 1
            _review_once(conn, "link_ambiguous", None, detail, now)
            continue
        if not usable:
            if candidates:
                out["inactive"] += 1
                _review_once(conn, "link_inactive_supplier", candidates[0].id, detail, now)
            else:
                out["no_match"] += 1
                _review_once(conn, "link_no_match", None, detail, now)
            continue
        try:
            ref = resolve_sku(conn, sku, refresh)
            if current(conn, int(ref.product_id), usable[0].id, None) is not None:
                out["existing"] += 1
                continue
            put_link(conn, usable[0].id, sku, LinkInput(source="inventory_export"), actor, rules, table, now=now, refresh=refresh)
            out["linked"] += 1
        except LinkError as exc:
            if exc.code == "link_sku_unknown":
                out["sku_unknown"] += 1
            elif exc.code in ("link_cost_invalid", "vat_unknown"):
                out["no_cost"] += 1
            elif exc.code == "link_currency_mismatch":
                _review_once(conn, "currency_mismatch", usable[0].id, detail, now)
            else:
                raise
    return out

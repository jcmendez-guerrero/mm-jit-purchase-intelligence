"""Apply a siweb.sync.completed.v1 payload to the inventory projections. Idempotent: re-applying changes nothing."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from db.tables import (
    ALL_WAREHOUSES,
    UNASSIGNED_WAREHOUSE,
    products,
    stock_lots,
    stock_movements,
    stock_snapshots,
    sync_applied,
    sync_issues,
    variants,
    warehouses,
)
from mmi_common.money import Money
from mmi_common.outbox import claim_newer
from mmi_common.time import parse_siweb_timestamp
from sqlalchemy import delete, insert, select, update
from sqlalchemy.engine import Connection

from projections.issues import open_issue, resolve, resolve_item

TOMBSTONE_AFTER_DEFAULT = 3
NO_STOCK_FIGURE = ("missing_stock", "unusable_stock_detail")    # not a problem for a service: it has no stock
NOT_FOR_INVENTORY = frozenset({"supplier_costs"})   # consumed by procurement-service
CHUNK = 500


def apply_payload(conn: Connection, doc: dict[str, Any], snapshot_date: date, tombstone_after: int = TOMBSTONE_AFTER_DEFAULT,
                  announced_at: datetime | None = None) -> int:
    """``announced_at``: time of the event. An item with newer data already applied is left alone; movements are always applied."""
    kind, at = doc["kind"], announced_at or datetime.now(UTC)
    if kind in NOT_FOR_INVENTORY:      # announced to every subscriber of the sync event; other services own these kinds
        return 0
    records = doc.get("records", [])
    if kind == "warehouses":
        return _warehouses(conn, _not_older(conn, kind, records, at))
    if kind == "products":
        return _products(conn, doc, at, tombstone_after)
    if kind == "variants":
        _tombstone_variants(conn, doc, at, tombstone_after)
        return _variants(conn, _not_older(conn, kind, records, at), snapshot_date)
    if kind == "lots":
        _vat_from_details(conn, doc.get("variant_details") or [], at)
        return _lots(conn, _not_older(conn, kind, records, at, "variant_id"), snapshot_date)
    if kind == "movements":
        return _movements(conn, records, {int(k): ",".join(v) for k, v in doc.get("quarantined", {}).items()})
    raise ValueError(f"unknown sync kind: {kind}")


def _not_older(conn: Connection, kind: str, records: list[dict[str, Any]], at: datetime, key: str = "id") -> list[dict[str, Any]]:
    fresh = claim_newer(conn, sync_applied, kind, [int(r[key]) for r in records if r.get(key) is not None], at)
    return [r for r in records if r.get(key) is None or int(r[key]) in fresh]


def _ensure_unassigned(conn: Connection) -> None:
    if conn.execute(select(warehouses.c.external_id).where(warehouses.c.external_id == UNASSIGNED_WAREHOUSE)).first() is None:
        conn.execute(insert(warehouses).values(external_id=UNASSIGNED_WAREHOUSE, name="Sin asignar", is_unassigned=True))


def _upsert(conn: Connection, table: Any, key: str, row: dict[str, Any]) -> None:
    if conn.execute(select(table.c[key]).where(table.c[key] == row[key])).first() is None:
        conn.execute(insert(table).values(**row))
    else:
        conn.execute(update(table).where(table.c[key] == row[key]).values(**{k: v for k, v in row.items() if k != key}))


def _warehouses(conn: Connection, records: list[dict[str, Any]]) -> int:
    _ensure_unassigned(conn)
    for r in records:
        _upsert(conn, warehouses, "external_id", {"external_id": int(r["id"]), "name": str(r.get("name") or r["id"]), "is_unassigned": False})
    return len(records)


def _vat(value: Any) -> Decimal | None:
    return None if value in (None, "") else Decimal(str(value))


def _text(value: Any, size: int) -> str | None:
    text = str(value).strip()[:size] if value is not None else ""
    return text or None


def _products(conn: Connection, doc: dict[str, Any], at: datetime, tombstone_after: int) -> int:
    listed = {int(r["id"]) for r in doc.get("records", [])}
    in_review = {int(i) for i in doc.get("ids_in_review") or ()} - listed       # the ERP lists them, only their row was defective
    records = _not_older(conn, "products", doc.get("records", []), at)
    if seen := claim_newer(conn, sync_applied, "products", in_review, at):
        conn.execute(update(products).where(products.c.external_id.in_(seen)).values(status="active", missed_syncs=0))
    for r in records:
        pid = int(r["id"])
        row = {"external_id": pid, "name": str(r.get("name") or pid), "status": "active", "missed_syncs": 0}
        if r.get("product_type") is not None:
            row["product_type"] = _text(r["product_type"], 40)
        for col, field, size in (("unit_of_measure", "unit_of_measure", 20), ("brand", "brand", 120), ("family", "category", 120)):
            if _text(r.get(field), size):                    # an absent or blank value keeps the stored one
                row[col] = _text(r[field], size)
        existing = conn.execute(select(products.c.external_id).where(products.c.external_id == pid)).first()
        if existing is None:
            conn.execute(insert(products).values(**row))
        else:  # reappearing reactivates; the VAT rate comes only from the variant details (price_tax_rate) and is kept here
            conn.execute(update(products).where(products.c.external_id == pid).values(**{k: v for k, v in row.items() if k != "external_id"}))
        if "product_type" in row:                            # services are marked on the product, whichever of product or variant arrives first
            conn.execute(update(variants).where(variants.c.product_id == pid).values(is_service=row["product_type"] == "service"))
            if row["product_type"] == "service":
                resolve(conn, sync_issues.c.code.in_(NO_STOCK_FIGURE),
                        sync_issues.c.variant_id.in_(select(variants.c.external_id).where(variants.c.product_id == pid)))
    # only a complete, reconciled list can prove a product is gone; a short list, or one with rows nobody can identify, never tombstones
    if doc.get("reconciled") and not doc.get("rows_without_id"):
        gone = [r for r in conn.execute(select(products.c.external_id, products.c.missed_syncs).where(products.c.status == "active")).all()
                if r.external_id not in listed | in_review]
        fresh = claim_newer(conn, sync_applied, "products", [r.external_id for r in gone], at)
        for row in gone:
            if row.external_id not in fresh:
                continue
            missed = row.missed_syncs + 1
            conn.execute(update(products).where(products.c.external_id == row.external_id).values(
                missed_syncs=missed, status="discontinued" if missed >= tombstone_after else "active"))
            if missed >= tombstone_after:                     # a discontinued product's issues are closed
                vids = list(conn.execute(select(variants.c.external_id).where(variants.c.product_id == row.external_id)).scalars())
                resolve(conn, sync_issues.c.variant_id.in_(vids))
                resolve(conn, sync_issues.c.entity == "product", sync_issues.c.external_id == str(row.external_id))
    return len(records)


def _tombstone_variants(conn: Connection, doc: dict[str, Any], at: datetime, tombstone_after: int) -> None:
    """As for products: a variant missing from several complete lists is no longer in the ERP. Listed ones are set by ``_variants``."""
    in_review = {int(i) for i in doc.get("ids_in_review") or ()}
    if seen := claim_newer(conn, sync_applied, "variants", in_review, at):          # listed, so its count starts again; its last state stays
        conn.execute(update(variants).where(variants.c.external_id.in_(seen)).values(missed_syncs=0))
        conn.execute(update(variants).where(variants.c.external_id.in_(seen), variants.c.status == "discontinued").values(status="active"))
    if not doc.get("reconciled") or doc.get("rows_without_id"):
        return
    listed = {int(r["id"]) for r in doc.get("records", [])} | in_review
    gone = [r for r in conn.execute(select(variants.c.external_id, variants.c.missed_syncs).where(variants.c.status != "discontinued")).all()
            if r.external_id not in listed]
    fresh = claim_newer(conn, sync_applied, "variants", [r.external_id for r in gone], at)
    for row in gone:
        if row.external_id not in fresh:
            continue
        missed = row.missed_syncs + 1
        conn.execute(update(variants).where(variants.c.external_id == row.external_id).values(
            missed_syncs=missed, **({"status": "discontinued"} if missed >= tombstone_after else {})))
        if missed >= tombstone_after:
            resolve(conn, sync_issues.c.variant_id == row.external_id, sync_issues.c.entity != "movement")


def _variants(conn: Connection, records: list[dict[str, Any]], snapshot_date: date) -> int:
    for r in records:
        vid = int(r["id"])
        pid = int(r["product_id"]) if r.get("product_id") is not None else None
        ptype = None
        if pid is not None:
            prod = conn.execute(select(products.c.external_id, products.c.product_type).where(products.c.external_id == pid)).first()
            if prod is None:
                conn.execute(insert(products).values(external_id=pid, name=str(r.get("product_name") or pid), status="active", missed_syncs=0))
            ptype = prod.product_type if prod else None
        family = _text(r.get("category"), 120)
        if pid is not None and family:                                    # the ERP category: blank or absent keeps what we have
            conn.execute(update(products).where(products.c.external_id == pid).values(family=family))
        unlimited = bool(r.get("is_infinite_stock"))
        row = {"external_id": vid, "product_id": pid, "sku": r.get("sku"), "name": r.get("name"), "reorder_point": r.get("reorder_point"),
               "price": Money.from_cents(str(r["price_cents"])).amount if r.get("price_cents") is not None else None,
               "price_confirmed_at": datetime.now(UTC) if r.get("price_cents") is not None else None,   # a sync that carries the price re-confirms it
               "is_service": ptype == "service" if ptype is not None else bool(r.get("is_service", False)),
               "is_infinite_stock": unlimited, "status": "inactive" if r.get("is_active") is False else "active", "missed_syncs": 0}
        row.update({k: r[k] for k in ("pack_size", "uom") if r.get(k) is not None})   # never overwritten by an absent value
        _upsert(conn, variants, "external_id", row)
        if unlimited:                                                     # no stock to measure: no snapshot, out of export and risks
            resolve_item(conn, "variants", vid, ["missing_stock", "malformed_record", "negative_stock"])
            resolve_item(conn, "lots", vid, ["stock_mismatch"])
            continue
        total = r.get("total_on_hand")
        if row["is_service"]:
            resolve(conn, sync_issues.c.variant_id == vid, sync_issues.c.code.in_(NO_STOCK_FIGURE))
            if total is None:
                continue
        if total is None:                                                 # unknown is not zero: no snapshot, and flagged
            open_issue(conn, "variants", "variant", vid, "missing_stock", vid)
            continue
        on_hand = int(total)
        resolve_item(conn, "variants", vid, ["missing_stock", "malformed_record"])
        if on_hand < 0:                                                   # kept as reported
            open_issue(conn, "variants", "variant", vid, "negative_stock", vid)
        else:
            resolve_item(conn, "variants", vid, ["negative_stock"])
        reserved = int(r.get("total_reserved", 0) or 0)
        available = int(r["total_available"]) if r.get("total_available") is not None else on_hand - reserved
        allocated = int(r["total_allocated"]) if r.get("total_allocated") is not None else None
        values = {"on_hand": on_hand, "available": available, "reserved": reserved, "allocated": allocated}
        where = (stock_snapshots.c.variant_id == vid) & (stock_snapshots.c.warehouse_id == ALL_WAREHOUSES) & (stock_snapshots.c.snapshot_date == snapshot_date)
        if conn.execute(select(stock_snapshots.c.variant_id).where(where)).first() is None:
            conn.execute(insert(stock_snapshots).values(variant_id=vid, warehouse_id=ALL_WAREHOUSES, snapshot_date=snapshot_date, **values))
        else:
            conn.execute(update(stock_snapshots).where(where).values(**values))
    return len(records)


def _vat_from_details(conn: Connection, details: list[dict[str, Any]], at: datetime) -> None:
    """The ERP selling tax rate becomes the product's rate when all its variants with a rate agree, also those of earlier batches;
    otherwise the stored rate stays. A variant sent without a rate keeps its last one."""
    fresh = claim_newer(conn, sync_applied, "tax_rates", [int(d["variant_id"]) for d in details
                                                          if _vat(d.get("price_tax_rate")) is not None or _vat(d.get("cost_tax_rate")) is not None], at)
    rates: dict[int, dict[int, Decimal]] = {}
    for d in details:
        if (cost_rate := _vat(d.get("cost_tax_rate"))) is not None and int(d["variant_id"]) in fresh:
            conn.execute(update(variants).where(variants.c.external_id == int(d["variant_id"])).values(erp_cost_vat_rate=cost_rate))
        rate = _vat(d.get("price_tax_rate"))
        if d.get("product_id") is not None and rate is not None and int(d["variant_id"]) in fresh:
            rates.setdefault(int(d["product_id"]), {})[int(d["variant_id"])] = rate
            conn.execute(update(variants).where(variants.c.external_id == int(d["variant_id"])).values(erp_vat_rate=rate))
    for pid, sent in rates.items():
        stored = conn.execute(select(variants.c.external_id, variants.c.erp_vat_rate).where(
            variants.c.product_id == pid, variants.c.erp_vat_rate.is_not(None))).all()
        found = set(({r.external_id: r.erp_vat_rate for r in stored} | sent).values())
        if len(found) == 1:
            conn.execute(update(products).where(products.c.external_id == pid).values(vat_rate=found.pop()))


def _safe_expiry(value: Any) -> date | None:
    try:
        return date.fromisoformat(value[:10]) if isinstance(value, str) and len(value) >= 10 and value[4] == "-" else None
    except ValueError:
        return None


def _movement_row(r: dict[str, Any], quarantined: bool, codes: str | None = None) -> dict[str, Any]:
    cost = r.get("unit_cost_cents")
    try:
        created = parse_siweb_timestamp(r["created_at"]).utc
    except (KeyError, ValueError):
        created, quarantined = None, True
    has_note = bool(r.get("has_note")) or bool((r.get("notes") or "").strip() if isinstance(r.get("notes"), str) else False)
    return {  # the note text itself is never copied anywhere
        "external_id": int(r["id"]), "created_at_utc": created, "created_at_raw": str(r.get("created_at")),
        "variant_id": int(r["variant_id"]),
        "warehouse_id": int(r["warehouse_id"]) if r.get("warehouse_id") is not None else UNASSIGNED_WAREHOUSE,
        "quantity": int(r["quantity"]), "movement_type": r.get("movement_type"), "reason": str(r["reason"]),
        "reference_type": r.get("reference_type"),
        "reference_id": str(r["reference_id"]) if r.get("reference_id") is not None else None,   # text in the ERP, stored unchanged
        "reference_number": r.get("reference_number"), "batch_number": r.get("batch_number"),
        "expiry_date": _safe_expiry(r.get("expiry_date")),
        "unit_cost": Money.from_cents(str(cost)).amount if cost not in (None, "") else None,
        "has_note": has_note, "quarantined": quarantined, "quarantine_codes": codes,
    }


def _movements(conn: Connection, records: list[dict[str, Any]], quarantined: dict[int, str]) -> int:
    _ensure_unassigned(conn)
    stored = 0
    for start in range(0, len(records), CHUNK):
        chunk = records[start:start + CHUNK]
        ids = [int(r["id"]) for r in chunk]
        resolve(conn, sync_issues.c.kind == "movements", sync_issues.c.external_id.in_([str(i) for i in ids]))   # read again, now usable
        known = set(conn.execute(select(stock_movements.c.external_id).where(stock_movements.c.external_id.in_(ids))).scalars())
        new_rows = []
        for r in chunk:
            if int(r["id"]) in known:
                continue
            rid = int(r["id"])
            new_rows.append(_movement_row(r, rid in quarantined, quarantined.get(rid)))
        if new_rows:
            conn.execute(insert(stock_movements), new_rows)
            stored += len(new_rows)
    return stored


def _lot_row(r: dict[str, Any], variant_id: int, seen_at: datetime) -> dict[str, Any] | None:
    """Tolerant of the field names the ERP uses for a lot; a lot with a malformed expiry keeps no expiry and is flagged upstream."""
    qty = r.get("quantity", r.get("on_hand", r.get("available")))
    if qty is None:
        return None
    return {"variant_id": variant_id, "warehouse_id": int(r["warehouse_id"]) if r.get("warehouse_id") is not None else UNASSIGNED_WAREHOUSE,
            "batch_number": r.get("batch_number", r.get("batch", r.get("lot_number"))), "expiry_date": _safe_expiry(r.get("expiry_date")),
            "quantity": int(qty), "seen_at": seen_at,
            "reserved": int(r.get("reserved") or 0), "available": int(r["available"]) if r.get("available") is not None else None}


def _lots(conn: Connection, records: list[dict[str, Any]], snapshot_date: date) -> int:
    """Replace the stored lots of every variant present in the batch (a batch is a complete picture of those variants)."""
    seen_at = datetime(snapshot_date.year, snapshot_date.month, snapshot_date.day, tzinfo=UTC)
    by_variant: dict[int, list[dict[str, Any]]] = {}
    levels: dict[int, int] = {}
    for r in records:
        vid = r.get("variant_id")
        if vid is None:
            continue
        row = _lot_row(r, int(vid), seen_at)
        by_variant.setdefault(int(vid), [])
        levels[int(vid)] = levels.get(int(vid), 0) + (row["quantity"] if row else 0)
        if row is not None and row["quantity"] != 0:         # a negative level is kept as reported
            by_variant[int(vid)].append(row)
    ids = list(by_variant)
    for start in range(0, len(ids), CHUNK):
        conn.execute(delete(stock_lots).where(stock_lots.c.variant_id.in_(ids[start:start + CHUNK])))
    lot_cols = {"variant_id", "warehouse_id", "batch_number", "expiry_date", "quantity", "seen_at"}
    rows = [{k: x[k] for k in lot_cols} for v in by_variant.values() for x in v]
    if rows:
        conn.execute(insert(stock_lots), rows)
    for vid, total in levels.items():                       # good detail arrived: its earlier problems are over
        resolve_item(conn, "lots", vid, ["unusable_stock_detail", "detail_not_found", "malformed_record"])
        if any(x["quantity"] < 0 for x in by_variant[vid]):
            open_issue(conn, "lots", "variant", vid, "negative_stock", vid)
        else:
            resolve_item(conn, "lots", vid, ["negative_stock"])
        _compare_with_total(conn, vid, total)
    unlimited = set(conn.execute(select(variants.c.external_id).where(variants.c.is_infinite_stock)).scalars())       # no stock to measure
    _warehouse_snapshots(conn, {vid: [] if vid in unlimited else x for vid, x in by_variant.items()}, snapshot_date)
    return len(rows)


def _compare_with_total(conn: Connection, vid: int, level_sum: int) -> None:
    """No comparison for unlimited stock: its last total is from before the change.
    ``stock_mismatch``: hidden after the first difference, listed after the second consecutive one, closed by a match."""
    latest = conn.execute(select(stock_snapshots.c.on_hand).where(stock_snapshots.c.variant_id == vid, stock_snapshots.c.warehouse_id == ALL_WAREHOUSES)
                          .order_by(stock_snapshots.c.snapshot_date.desc()).limit(1)).scalar()
    if latest is None or conn.execute(select(variants.c.is_infinite_stock).where(variants.c.external_id == vid)).scalar():
        return
    if latest == level_sum:
        resolve_item(conn, "lots", vid, ["stock_mismatch"])
    else:
        open_issue(conn, "lots", "variant", vid, "stock_mismatch", vid, confirmed=False)


def _warehouse_snapshots(conn: Connection, by_variant: dict[int, list[dict[str, Any]]], snapshot_date: date) -> None:
    """Per-warehouse stock for the day, from the lots (the variants list only gives company-wide totals). Replaces that day's rows."""
    for vid, lots in by_variant.items():
        conn.execute(delete(stock_snapshots).where(stock_snapshots.c.variant_id == vid, stock_snapshots.c.snapshot_date == snapshot_date,
                                                   stock_snapshots.c.warehouse_id != ALL_WAREHOUSES))
        per_wh: dict[int, list[int]] = {}
        for lot in lots:
            sums = per_wh.setdefault(lot["warehouse_id"], [0, 0, 0])
            avail = lot["available"] if lot.get("available") is not None else lot["quantity"] - lot.get("reserved", 0)
            for i, value in enumerate((lot["quantity"], lot.get("reserved", 0), avail)):
                sums[i] += value
        if per_wh:
            conn.execute(insert(stock_snapshots), [{"variant_id": vid, "warehouse_id": wh, "snapshot_date": snapshot_date, "on_hand": q, "reserved": res, "available": av}
                                                   for wh, (q, res, av) in per_wh.items()])

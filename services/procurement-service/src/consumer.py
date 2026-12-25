"""T146 / T148 / T149 / T150: the procurement-in queue consumer and the receipt poll.

* siweb.cost.write_completed.v1  -> record the writer's outcome on the cost write request
* forecast.completed.v1          -> remember the latest run (freshness) for the proposal screen and alerts
* siweb.sync.completed.v1        -> kind "supplier_costs": ingest ERP supplier rows; kind "lots": the ERP tax rate of each variant
                                    (feature 022); every other kind is acknowledged (a movement's unit cost never becomes a supplier cost)
* inventory.snapshot.created.v1  -> acknowledged (stock is read on demand when a proposal is generated)
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, Protocol

from costs.directory import apply_erp_vat
from costs.lot_lookup import LotsSource, fetch_lots
from costs.median_suggestion import request_median_write
from costs.pvp import PvpSource
from costs.recargo import load_table
from costs.rules import load_rules
from costs.siweb_import import import_supplier_rows
from costs.writes import WriteError, apply_outcome
from db.tables import forecast_runs_seen, inbound_order_lines, inbox, product_refs, receipt_cursor, sync_applied
from mmi_common.bus import MessageBus
from mmi_common.dispatch import BlobReader, DispatchStats, Handler, RejectMessageError, consume_queue
from mmi_common.outbox import claim_newer
from orders.reconcile import Receipt, reconcile_receipts
from proposals.publisher import BlobWriter
from sqlalchemy import insert, select, update
from sqlalchemy.engine import Connection, Engine

QUEUE = "procurement-in"
WRITE_COMPLETED = "siweb.cost.write_completed.v1"
FORECAST = "forecast.completed.v1"
SYNC = "siweb.sync.completed.v1"
SNAPSHOT = "inventory.snapshot.created.v1"


def supplier_rows_from_payload(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalise ERP supplier rows (purchase_cost_cents may be fractional); the tax identifier is never read."""
    rows = []
    for r in doc.get("records", []):
        cents = r.get("purchase_cost_cents")
        rows.append({"product_id": int(r["product_id"]), "contact_id": int(r["contact_id"]), "supplier_name": r.get("supplier_name"),
                     "purchase_cost": None if cents is None else Decimal(str(cents)) / 100, "currency": r.get("currency") or "EUR",
                     "lead_time_days": r.get("lead_time_days"), "min_order_qty": r.get("min_order_qty"),
                     "supplier_reference": r.get("supplier_reference"), "is_preferred": r.get("is_preferred")})
    return rows


@dataclass
class ProcurementConsumer:
    now: datetime | None = None

    def handlers(self) -> dict[str, Handler]:
        def completed(conn: Connection, env: dict[str, Any], payload: bytes) -> None:
            doc = json.loads(payload)
            try:
                apply_outcome(conn, doc["cost_write_request_id"], doc["outcome"], int(doc.get("attempts", 0)), doc.get("error"), self.now)
            except (WriteError, KeyError) as exc:
                raise RejectMessageError from exc

        def forecast(conn: Connection, env: dict[str, Any], payload: bytes) -> None:
            doc = json.loads(payload)
            if conn.execute(select(forecast_runs_seen.c.run_id).where(forecast_runs_seen.c.run_id == doc["run_id"])).first() is None:
                conn.execute(insert(forecast_runs_seen).values(run_id=doc["run_id"], input_hash=doc["input_hash"], eligible_count=int(doc["eligible_count"]),
                                                               received_at=self.now or datetime.now(UTC)))

        def sync(conn: Connection, env: dict[str, Any], payload: bytes) -> None:
            doc = json.loads(payload)
            announced = datetime.fromisoformat(env["occurred_at"].replace("Z", "+00:00"))   # an item with newer data applied is left alone
            if doc.get("kind") == "lots" and doc.get("variant_details"):
                rated = {int(d["variant_id"]) for d in doc["variant_details"] if d.get("price_tax_rate") is not None}
                late = rated - claim_newer(conn, sync_applied, "tax_rates", rated, announced)
                apply_erp_vat(conn, [d for d in doc["variant_details"] if d["variant_id"] not in late], load_rules(conn), load_table(conn), self.now or datetime.now(UTC))
            if doc.get("kind") != "supplier_costs":
                return
            rows, read = supplier_rows_from_payload(doc), {int(p) for p in doc.get("products_read") or ()}
            fresh = claim_newer(conn, sync_applied, "supplier_costs", read | {r["product_id"] for r in rows}, announced)
            import_supplier_rows(conn, [r for r in rows if r["product_id"] in fresh], load_rules(conn), load_table(conn), self.now, products_read=read & fresh)

        def ack(conn: Connection, env: dict[str, Any], payload: bytes) -> None:
            return None

        return {WRITE_COMPLETED: completed, FORECAST: forecast, SYNC: sync, SNAPSHOT: ack}


def consume_once(engine: Engine, bus: MessageBus, blobs: BlobReader, queue: str = QUEUE, now: datetime | None = None) -> DispatchStats:
    return consume_queue(engine, bus, blobs, queue, inbox, ProcurementConsumer(now).handlers(), now)


class ReceiptSource(Protocol):
    def fetch_after(self, after_id: int) -> list[dict[str, Any]]: ...


def _read_ahead(conn: Connection, lots: Any, pvp: Any, variant_ids: set[int]) -> tuple[Any, Any]:
    """The same two sources with the answers for these variants, when ordered, already read: matching locks the live proposals, and the inventory
    service may take seconds (feature 022, T108). Anything else, such as an order confirmed meanwhile, is asked for as before."""
    products = select(product_refs.c.product_id).where(product_refs.c.variant_id.in_(select(inbound_order_lines.c.variant_id).where(inbound_order_lines.c.variant_id.in_(variant_ids))))
    groups: dict[int, list[int]] = {}
    for r in conn.execute(select(product_refs.c.product_id, product_refs.c.variant_id).where(product_refs.c.product_id.in_(products))).all():
        groups.setdefault(r.product_id, []).append(int(r.variant_id))
    known = {v for g in groups.values() for v in g}
    stock = [x for g in groups.values() for x in fetch_lots(lots, g)]
    ahead = SimpleNamespace(in_stock=lambda ids: [x for x in stock if x["variant_id"] in ids] if known.issuperset(ids) else lots.in_stock(ids))
    if pvp is None:
        return ahead, None
    name = "quotes" if hasattr(pvp, "quotes") else "prices"
    ask = getattr(pvp, name)
    found = {k: v for g in groups.values() for k, v in ask(g).items()}
    return ahead, SimpleNamespace(**{name: lambda ids: {k: v for k, v in found.items() if k in ids} if known.issuperset(ids) else ask(ids)})


def sync_receipts(conn: Connection, source: ReceiptSource, now: datetime | None = None, writer: BlobWriter | None = None,
                  lots: LotsSource | None = None, pvp: PvpSource | None = None) -> dict[str, int]:
    """Poll inventory-service for supplier receipts after the cursor, match them to confirmed orders, advance the cursor."""
    row = conn.execute(select(receipt_cursor.c.last_movement_id).where(receipt_cursor.c.id == 1)).first()
    after = int(row.last_movement_id) if row else 0
    items = source.fetch_after(after)
    if not items:
        return {"fetched": 0, "matched": 0, "unmatched": 0, "excess": 0}
    if writer is not None and lots is not None:
        lots, pvp = _read_ahead(conn, lots, pvp, {int(x["variant_id"]) for x in items})
    res = reconcile_receipts(conn, [Receipt(int(x["movement_id"]), int(x["variant_id"]), int(x["qty"]), x.get("reference"), x.get("batch_number")) for x in items], now, writer)
    requests = 0
    if writer is not None and lots is not None:
        # one cost-update request per (product, supplier) whose lots changed; a failed lookup raises and rolls the whole pass back for a clean retry
        done: set[tuple[int, str]] = set()
        for variant_id, supplier_id in sorted(res.pairs):
            pid = conn.execute(select(product_refs.c.product_id).where(product_refs.c.variant_id == variant_id)).scalar()
            if pid is None or (pid, supplier_id) in done:
                continue
            done.add((pid, supplier_id))
            out = request_median_write(conn, lots, int(pid), supplier_id, "receipt_matched", "system:receipt-match", now, pvp)
            requests += 1 if out.request is not None else 0
    newest = max(int(x["movement_id"]) for x in items)
    if row is None:
        conn.execute(insert(receipt_cursor).values(id=1, last_movement_id=newest))
    else:
        conn.execute(update(receipt_cursor).where(receipt_cursor.c.id == 1).values(last_movement_id=newest))
    return {"fetched": len(items), "matched": res.matched, "unmatched": len(res.unmatched), "excess": len(res.excess), "cost_requests": requests}

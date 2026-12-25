"""T149: per-item collections that need one request per variant or product: stock lots and supplier costs.

Feature 022: lots come from the variant detail (``GET /variants/{id}``, its ``stock_levels``); the item list is read once
per cycle and kept in the checkpoint; a 404 skips the item with the issue ``detail_not_found``; an unusable detail emits
nothing so inventory keeps the stored lots. Only fields of ``contract/shapes.py`` are stored.

A full cycle can exceed one night's request budget, so each run works through the items after a persisted cursor and stops
when the budget is spent; the next night continues. Each batch is announced on its own (inventory replaces the lots of the
variants in a batch; procurement ingests the supplier rows). The cycle is reconciled when every item listed at its start was
processed. An ERP or network error, or a rejected token, also keeps what was read before it (``failed``, with its reason), so no
detail is asked for twice in a cycle. ``supplier_cif`` and notes are stripped before anything is written.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from client.reader import AuthExpiredError, BudgetExhaustedError, ReaderClient, ShapeError, SiwebError
from contract.shapes import Judge, keep, problems, whole
from db.tables import raw_payload_index, sync_checkpoints, sync_runs
from mapping.normalise import parse_expiry
from mmi_common.time import get_correlation_id, set_correlation_id
from outbox.publisher import publish_sync_completed
from sqlalchemy import insert, select, update
from sqlalchemy.engine import Engine
from storage.blob import BlobStore

from sync.raw_store import DEFAULT_RETENTION_DAYS, write_raw
from sync.runner import MovementSync, RunResult, issue


@dataclass(frozen=True)
class ItemSpec:
    kind: str
    list_path: str
    item_path: str            # contains {id}
    tag: str                  # key added to every row so the consumer knows which item it belongs to


SPECS = {
    "lots": ItemSpec("lots", "/api/public/inventory/variants", "/api/public/inventory/variants/{id}", "variant_id"),
    "supplier_costs": ItemSpec("supplier_costs", "/api/public/inventory/products", "/api/public/inventory/products/{id}/suppliers", "product_id"),
}


def _rate(value: Any) -> str | None:
    return None if value is None else str(value)


def lot_records(vid: int, detail: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any] | None, list[str]]:
    """Records for one variant detail, its ``variant_details`` row, and the issue codes found."""
    found = problems("lots", detail)
    if [p for p in found if not p.startswith("stock_levels.")]:
        return [], None, ["malformed_record"]
    info = {"variant_id": vid, "product_id": int(detail["product_id"]), "sku": detail.get("sku"), "name": detail.get("name"),
            "price_tax_rate": _rate(detail.get("price_tax_rate")), "cost_tax_rate": _rate(detail.get("cost_tax_rate"))}
    levels = detail["stock_levels"]
    counts = ("on_hand", "reserved", "available")
    if found or any(lv.get(k) is not None and not whole(lv[k]) for lv in levels for k in counts):
        return [], info, ["unusable_stock_detail"]                     # fractions and missing quantities are bad records, not rounded
    if not levels:
        if detail.get("is_infinite_stock") or detail.get("total_on_hand") == 0:
            return [{"variant_id": vid, "quantity": 0}], info, []          # tells inventory this variant now has no lots
        return [], info, ["unusable_stock_detail"]                     # empty levels with a positive or unknown total: keep stored lots
    codes = []
    for lv in levels:
        try:
            parse_expiry(lv.get("expiry_date"))
        except ValueError:
            codes = ["malformed_expiry"]                               # kept: inventory stores no expiry for that lot
    recs = [{"variant_id": vid, "warehouse_id": lv.get("warehouse_id"), "batch_number": lv.get("batch_number"), "expiry_date": lv.get("expiry_date"),
             "on_hand": int(lv["on_hand"]), "reserved": None if lv.get("reserved") is None else int(lv["reserved"]),
             "available": None if lv.get("available") is None else int(lv["available"])} for lv in levels]
    return recs, info, codes


@dataclass
class PerItemSync:
    reader: ReaderClient
    engine: Engine
    store: BlobStore
    kind: str
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    retention_days: int = DEFAULT_RETENTION_DAYS
    max_items: int | None = None
    processed_ids: list[int] = field(default_factory=list)

    def run(self) -> RunResult:
        spec = SPECS[self.kind]
        now, cid, run_id = self.clock(), get_correlation_id() or set_correlation_id(), str(uuid.uuid4())
        with self.engine.connect() as conn:
            cp = conn.execute(select(sync_checkpoints).where(sync_checkpoints.c.kind == self.kind)).first()
        cursor: dict[str, Any] = (cp.backfill_cursor if cp and cp.backfill_cursor else {}) or {}
        after, done_before = int(cursor.get("after_id", 0)), int(cursor.get("processed", 0))
        start_requests = self.reader.requests_made
        records: list[dict[str, Any]] = []
        details: list[dict[str, Any]] = []
        read_ok: list[int] = []
        processed: list[int] = []
        issues: list[dict[str, Any]] = []
        cycle_done = drift = False
        failure: str | None = None
        ids: list[int] = [int(i) for i in cursor.get("ids") or []]           # listed once per cycle, kept in the checkpoint
        cycle_started = cursor.get("cycle_started_at") or now.isoformat()
        entity = "variant" if self.kind == "lots" else "product"
        judge = Judge(self.kind)                                            # each detail or supplier list, judged in blocks (R9)
        unlisted = 0                                                        # list rows without a usable identifier
        in_review: set[int] = set()
        try:
            if not ids:
                listed = [r.get("id") if isinstance(r, dict) else None for _, _, rows in self.reader.pages(spec.list_path) for r in rows]
                ids = sorted({i for i in listed if type(i) is int})
                unlisted = sum(type(i) is not int for i in listed)
                issues += [issue(self.kind, entity, None, "malformed_record")] * unlisted
                drift = not ids                                             # no usable identifier in the whole list
            todo = [i for i in ids if i > after]
            batch = todo[: self.max_items] if self.max_items else todo
            for item_id in batch:
                known_issues = len(issues)
                try:
                    data = self.reader.get(spec.item_path.format(id=item_id)).get("data")
                except SiwebError as exc:
                    if exc.status != 404:
                        raise
                    issues.append(issue(self.kind, entity, item_id, "detail_not_found", item_id if self.kind == "lots" else None))
                    processed.append(item_id)
                    in_review.add(item_id)
                    continue
                if judge.add(data if self.kind != "lots" and isinstance(data, list) else [data]):
                    break                                                    # the ERP changed: ask for nothing more
                if self.kind == "lots":
                    recs, info, codes = lot_records(item_id, data if isinstance(data, dict) else {})
                    records += recs
                    details += [info] if info else []
                    issues += [issue("lots", "variant", item_id, c, item_id) for c in codes]
                elif not isinstance(data, list):                             # no list: not read, so none of its links counts as removed
                    issues.append(issue(self.kind, entity, item_id, "malformed_record"))
                else:
                    for r in data:
                        if problems("supplier_costs", r):
                            issues.append(issue("supplier_costs", "supplier_link", r.get("contact_id") if isinstance(r, dict) else None, "malformed_record"))
                        else:
                            records.append({**keep("supplier_costs", r), spec.tag: item_id})
                    if not any(problems("supplier_costs", r) for r in data):   # a defective row may hide a supplier still listed
                        read_ok.append(item_id)
                processed.append(item_id)
                if len(issues) > known_issues:
                    in_review.add(item_id)
            cycle_done = len(processed) == len(todo)
        except BudgetExhaustedError:
            pass                                                            # resume after the last completed item next night
        except ShapeError:
            drift = True
        except AuthExpiredError:
            failure = "token_rejected"
        except SiwebError:
            failure = "error"
        drift = drift or bool(judge.drift)
        if drift:                                    # the ERP changed this kind: nothing of the run is stored, the position stays
            records, details, read_ok, issues, processed, cycle_done, unlisted = [], [], [], [], [], False, 0
            in_review = set()
        total = len(ids) if ids else int(cursor.get("total", 0))
        status = "failed" if failure or drift else ("committed" if cycle_done else "partial")
        reconciled = cycle_done and done_before + len(processed) == total
        errors = len(in_review) + unlisted                               # counts are items, not lots or links (FR-023)
        res = RunResult(run_id, status, fetched=len(processed) + unlisted, stored=len(processed) - len(in_review), errors=errors, siweb_total=total, reconciled=reconciled,
                        requests_used=self.reader.requests_made - start_requests, record_ids=processed, issues=issues,
                        reason=failure or ("contract_drift" if drift else None))
        self.processed_ids = processed
        with self.engine.begin() as conn:
            conn.execute(insert(sync_runs).values(
                id=run_id, kind=self.kind, status=status, started_at=now, finished_at=self.clock(), counts_fetched=res.fetched, counts_stored=res.stored,
                counts_errors=res.errors, siweb_total=total, reconciled=reconciled, requests_used=res.requests_used,
                cycle_started_at=datetime.fromisoformat(cycle_started), cycle_processed=done_before + len(processed)))
            MovementSync._record_issues(conn, run_id, [(i["entity"], i["external_id"], i["code"], "see code", True) for i in issues])
            if processed:
                doc: dict[str, Any] = {"run_id": run_id, "kind": self.kind, "reconciled": reconciled, "counts_stored": len(records), "records": records}
                if self.kind == "lots":
                    doc["variant_details"] = details
                else:
                    doc["products_read"] = read_ok                       # a successful list, even empty: links missing from it were removed
                raw = write_raw(self.store, self.kind, run_id, doc, now, self.retention_days)
                conn.execute(insert(raw_payload_index).values(blob_uri=raw.uri, run_id=run_id, sha256=raw.sha256, fetched_at=now, expires_at=raw.expires_at))
                publish_sync_completed(conn, run_id, raw, cid)
            if not drift:
                new_cursor = None if cycle_done else {"after_id": processed[-1] if processed else after, "processed": done_before + len(processed), "total": total,
                                                      "ids": ids, "cycle_started_at": cycle_started}
                if cp is None:
                    conn.execute(insert(sync_checkpoints).values(kind=self.kind, backfill_cursor=new_cursor))
                else:
                    conn.execute(update(sync_checkpoints).where(sync_checkpoints.c.kind == self.kind).values(backfill_cursor=new_cursor))
        return res

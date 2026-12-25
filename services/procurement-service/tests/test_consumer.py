"""T146 / T148 / T149 / T150: procurement-in consumer, supplier-row ingestion, receipt polling and the worker pass."""

import json
import uuid
from datetime import timedelta
from decimal import Decimal

from conftest import NOW, add_product, add_supplier
from consumer import consume_once, supplier_rows_from_payload, sync_receipts
from costs.rules import CostRules
from costs.store import NewCost, add_version, current
from costs.writes import request_write
from db.tables import cost_write_requests, forecast_runs_seen, outbox, receipt_cursor, suppliers
from mmi_common.blobs import FileBlobs
from mmi_common.bus import POISON_SUFFIX, InMemoryBus, new_envelope
from sqlalchemy import func, insert, select
from worker import run_once

D = Decimal


def announce(bus, tmp_path, type_, doc):
    data = json.dumps(doc).encode()
    p = tmp_path / f"{uuid.uuid4()}.json"
    p.write_bytes(data)
    env = new_envelope(type_, str(uuid.uuid4()), data, p.as_uri(), str(uuid.uuid4()))
    bus.send("procurement-in", env)
    return env


def count(engine, table):
    with engine.connect() as c:
        return c.execute(select(func.count()).select_from(table)).scalar_one()


def test_supplier_rows_never_carry_the_tax_identifier_and_convert_cents():
    rows = supplier_rows_from_payload({"records": [{"product_id": 1, "contact_id": 9, "supplier_name": "P", "supplier_cif": "A00000000", "purchase_cost_cents": 1052.5,
                                                    "lead_time_days": 3, "min_order_qty": 2}, {"product_id": 2, "contact_id": 9, "purchase_cost_cents": None}]})
    assert rows[0]["purchase_cost"] == D("10.525") and "supplier_cif" not in rows[0] and rows[1]["purchase_cost"] is None


def test_supplier_cost_syncs_create_suppliers_costs_and_erp_links(engine, tmp_path):
    bus = InMemoryBus()
    announce(bus, tmp_path, "siweb.sync.completed.v1", {"kind": "supplier_costs", "records": [
        {"product_id": 1, "contact_id": 9, "supplier_name": "Proveedor Sintetico", "supplier_cif": "A00000000", "purchase_cost_cents": 1000},
        {"product_id": 2, "contact_id": 9, "supplier_name": "Proveedor Sintetico", "purchase_cost_cents": None}]})
    announce(bus, tmp_path, "siweb.sync.completed.v1", {"kind": "movements", "records": []})                   # other kinds are acknowledged
    stats = consume_once(engine, bus, FileBlobs(tmp_path))
    assert stats.applied == 2 and stats.rejected == 0
    with engine.connect() as c:
        sid = c.execute(select(suppliers.c.id)).scalar_one()
        assert D(str(current(c, 1, sid).cost_with_recargo)) == D("10.0000") and current(c, 2, sid) is None
    assert "A00000000" not in str(engine.connect().execute(select(suppliers)).all())


def test_forecast_completed_is_recorded_once(engine, tmp_path):
    bus = InMemoryBus()
    for _ in range(2):
        announce(bus, tmp_path, "forecast.completed.v1", {"run_id": "run-1", "input_hash": "h" * 64, "eligible_count": 7})
    consume_once(engine, bus, FileBlobs(tmp_path))
    assert count(engine, forecast_runs_seen) == 1


def test_a_writer_outcome_updates_the_request_and_unknown_requests_are_poisoned(engine, tmp_path):
    with engine.begin() as c:
        sid = add_supplier(c)
        from db.tables import erp_supplier_links

        c.execute(insert(erp_supplier_links).values(product_id=1, supplier_id=sid, has_cost=False, last_seen_at=NOW))
        cost = add_version(c, NewCost(product_id=1, supplier_id=sid, cost_with_recargo=D("5"), source="manual", actor="b"), CostRules(), NOW)
        rid = request_write(c, cost.id, "missing_cost", "b", NOW).request.id
    bus = InMemoryBus()
    announce(bus, tmp_path, "siweb.cost.write_completed.v1", {"cost_write_request_id": rid, "outcome": "retrying", "attempts": 2, "error": "HTTP 503"})
    announce(bus, tmp_path, "siweb.cost.write_completed.v1", {"cost_write_request_id": "nope", "outcome": "succeeded", "attempts": 1})
    stats = consume_once(engine, bus, FileBlobs(tmp_path))
    assert stats.applied == 1 and stats.rejected == 1 and bus.depth("procurement-in" + POISON_SUFFIX) == 1
    with engine.connect() as c:
        r = c.execute(select(cost_write_requests)).one()
    assert (r.status, r.attempts, r.last_error) == ("retrying", 2, "HTTP 503")


class Receipts:
    def __init__(self, items):
        self.items, self.calls = items, []

    def fetch_after(self, after_id):
        self.calls.append(after_id)
        return [x for x in self.items if x["movement_id"] > after_id]


def confirmed_order(engine, tmp_path):
    from approvals.workflow import decide, submit
    from builders import flat_forecast, inputs, offer, terms, variant
    from mmi_common.auth import Principal
    from orders.confirm import ConfirmLine, confirm_order
    from proposals.generate import generate, store

    class Users:
        def active_approvers(self):
            return {"approver-2"}

    class W:
        def put(self, n, d):
            return "file:///dev/null"

    with engine.begin() as c:
        sa = add_supplier(c)
        pid = store(c, generate(inputs([variant(1, [offer(sa, "1.00")], flat_forecast(1.0))], [terms(sa)]), 10), "buyer-1", "2026-W46", None, NOW)
        submit(c, pid, "buyer-1", 1, Users(), NOW)
        decide(c, pid, Principal("approver-2", frozenset({"approver"}), NOW - timedelta(minutes=1)), 1, now=NOW)
        confirm_order(c, pid, sa, [ConfirmLine(1, 10, D("1.00"))], "buyer-1", W(), NOW, erp_purchase_ref=77)


def test_receipts_are_polled_after_the_cursor_matched_and_never_applied_twice(engine, tmp_path):
    confirmed_order(engine, tmp_path)
    src = Receipts([{"movement_id": 5, "variant_id": 1, "qty": 4, "reference": "Compra #77"}, {"movement_id": 6, "variant_id": 9, "qty": 1, "reference": None}])
    with engine.begin() as c:
        out = sync_receipts(c, src, NOW)
    assert out == {"fetched": 2, "matched": 1, "unmatched": 1, "excess": 0, "cost_requests": 0}
    with engine.begin() as c:
        assert sync_receipts(c, src, NOW)["fetched"] == 0
        assert c.execute(select(receipt_cursor.c.last_movement_id)).scalar_one() == 6
    assert src.calls == [0, 6]


def test_worker_pass_consumes_reconciles_and_relays(engine, tmp_path):
    confirmed_order(engine, tmp_path)
    bus = InMemoryBus()
    announce(bus, tmp_path, "forecast.completed.v1", {"run_id": "run-2", "input_hash": "h" * 64, "eligible_count": 3})
    out = run_once(engine, bus, FileBlobs(tmp_path), Receipts([{"movement_id": 1, "variant_id": 1, "qty": 10, "reference": 77}]))
    assert out["applied"] == 1 and out["receipts"]["matched"] == 1 and out["failed"] == 0 and out["relayed"] >= 1
    assert bus.depth("inventory-in") == 1                                                                         # procurement.order.confirmed.v1 reached inventory
    assert bus.receive("inventory-in", 1)[0].body["type"] == "procurement.order.confirmed.v1"
    with engine.connect() as c:
        assert all(r.status == "sent" for r in c.execute(select(outbox)).all())


def test_worker_without_an_inventory_url_skips_receipts(engine, tmp_path):
    out = run_once(engine, InMemoryBus(), FileBlobs(tmp_path), None)
    assert out["receipts"] == {} and out["applied"] == 0


# --- feature 022 (T058): supplier details from the ERP ------------------------------------------------------------------

from db.tables import erp_supplier_links, supplier_costs, supplier_review_items  # noqa: E402


def supplier_sync(engine, tmp_path, records, products_read=None, now=None):
    bus = InMemoryBus()
    doc = {"kind": "supplier_costs", "records": records, **({"products_read": products_read} if products_read is not None else {})}
    announce(bus, tmp_path, "siweb.sync.completed.v1", doc)
    stats = consume_once(engine, bus, FileBlobs(tmp_path), now=now or NOW)
    assert stats.applied == 1 and stats.rejected == 0


def link(engine, pid):
    with engine.connect() as c:
        return c.execute(select(erp_supplier_links).where(erp_supplier_links.c.product_id == pid)).one()


def test_reference_and_preferred_mark_are_stored(engine, tmp_path):
    supplier_sync(engine, tmp_path, [{"product_id": 1, "contact_id": 9, "supplier_name": "P", "purchase_cost_cents": 1000,
                                      "supplier_reference": "REF-SYN-1", "is_preferred": True}])
    row = link(engine, 1)
    assert (row.supplier_reference, row.is_preferred, row.removed_at) == ("REF-SYN-1", True, None)


def test_absent_lead_time_or_minimum_keeps_the_buyers_value(engine, tmp_path):
    with engine.begin() as c:
        sid = add_supplier(c, contact_id=9)
        add_version(c, NewCost(product_id=1, supplier_id=sid, cost_with_recargo=D("9"), source="manual", actor="buyer-1", lead_time_days=4, min_order_qty=6),
                    CostRules(), NOW)
    supplier_sync(engine, tmp_path, [{"product_id": 1, "contact_id": 9, "purchase_cost_cents": 1000, "lead_time_days": None}])
    with engine.connect() as c:
        now = current(c, 1, sid)
    assert D(str(now.cost_with_recargo)) == D("10") and (now.lead_time_days, now.min_order_qty) == (4, 6)
    supplier_sync(engine, tmp_path, [{"product_id": 1, "contact_id": 9, "purchase_cost_cents": 1000}])
    with engine.connect() as c:
        assert current(c, 1, sid).version == now.version                         # unchanged: no new version


def test_a_movement_unit_cost_never_creates_a_supplier_cost(engine, tmp_path):
    bus = InMemoryBus()
    announce(bus, tmp_path, "siweb.sync.completed.v1", {"kind": "movements", "records": [
        {"id": 1, "variant_id": 5, "warehouse_id": 1, "quantity": 3, "reason": "purchase_receipt", "unit_cost_cents": 999}]})
    consume_once(engine, bus, FileBlobs(tmp_path))
    assert count(engine, supplier_costs) == 0 and count(engine, suppliers) == 0


def test_a_supplier_missing_from_a_read_product_is_marked_removed_and_keeps_its_costs(engine, tmp_path):
    row = {"product_id": 1, "contact_id": 9, "supplier_name": "P", "purchase_cost_cents": 1000}
    other = {"product_id": 2, "contact_id": 9, "supplier_name": "P", "purchase_cost_cents": 500}
    supplier_sync(engine, tmp_path, [row, other], products_read=[1, 2])
    supplier_sync(engine, tmp_path, [], products_read=[1])                         # product 1 read: supplier gone; product 2 not read
    supplier_sync(engine, tmp_path, [], products_read=[1])
    assert link(engine, 1).removed_at is not None and link(engine, 2).removed_at is None
    with engine.connect() as c:
        open_items = c.execute(select(supplier_review_items).where(supplier_review_items.c.kind == "link_removed", supplier_review_items.c.status == "open")).all()
        sid = c.execute(select(suppliers.c.id)).scalar_one()
        assert len(open_items) == 1 and current(c, 1, sid) is not None
    supplier_sync(engine, tmp_path, [row], products_read=[1])                      # it returns
    assert link(engine, 1).removed_at is None


def test_a_removed_link_counts_as_no_link_for_a_cost_write_until_it_returns(engine, tmp_path):
    row = {"product_id": 1, "contact_id": 9, "supplier_name": "P", "purchase_cost_cents": None}
    supplier_sync(engine, tmp_path, [row], products_read=[1])
    supplier_sync(engine, tmp_path, [], products_read=[1])
    with engine.begin() as c:
        sid = c.execute(select(suppliers.c.id)).scalar_one()
        cost = add_version(c, NewCost(product_id=1, supplier_id=sid, cost_with_recargo=D("5"), source="manual", actor="b"), CostRules(), NOW)
        rid = request_write(c, cost.id, "missing_cost", "b", NOW).request.id
        assert c.execute(select(cost_write_requests.c.status).where(cost_write_requests.c.id == rid)).scalar_one() == "pending_link"
    supplier_sync(engine, tmp_path, [row], products_read=[1])
    with engine.connect() as c:
        assert c.execute(select(cost_write_requests.c.status).where(cost_write_requests.c.id == rid)).scalar_one() == "pending_review"


def test_a_late_event_replaces_no_newer_supplier_cost_link_or_tax_rate(engine, tmp_path):
    """Feature 022 (T105): announced in one order, delivered in the other."""
    from db.tables import erp_supplier_links, product_refs

    def links(contacts, cents, read=(1,)):
        return {"kind": "supplier_costs", "products_read": list(read), "records": [
            {"product_id": p, "contact_id": k, "supplier_name": f"Proveedor {k}", "purchase_cost_cents": cents} for p in read for k in contacts]}

    def rate(value):
        return {"kind": "lots", "records": [], "variant_details": [{"variant_id": 5, "product_id": 1, "sku": "SYN-5", "name": "V", "price_tax_rate": value}]}

    bus = InMemoryBus()
    for d in (links((8,), 100, read=(1, 2)), rate("10"), links((9,), 2000), rate("21")):
        announce(bus, tmp_path, "siweb.sync.completed.v1", d)
    bus.queues["procurement-in"] = dict(reversed(list(bus.queues["procurement-in"].items())))
    assert consume_once(engine, bus, FileBlobs(tmp_path)).applied == 4
    with engine.connect() as c:
        found = {(r.product_id, r.external_contact_id): r.removed_at for r in c.execute(
            select(erp_supplier_links.c.product_id, erp_supplier_links.c.removed_at, suppliers.c.external_contact_id)
            .join(suppliers, suppliers.c.id == erp_supplier_links.c.supplier_id)).all()}
        assert found == {(1, 9): None, (2, 8): None}                                    # product 2 has nothing newer, so it is applied
        assert c.execute(select(product_refs.c.vat_rate)).scalar_one() == 21


def test_lots_and_prices_are_read_before_the_receipts_are_matched(engine, tmp_path, monkeypatch):
    """T108 (feature 022): matching locks the live proposals, so no other service is asked after it."""
    import consumer
    from db.tables import erp_supplier_links

    confirmed_order(engine, tmp_path)
    with engine.begin() as c:
        add_product(c, 1, 10)
        c.execute(insert(erp_supplier_links).values(product_id=10, supplier_id=c.execute(select(suppliers.c.id)).scalar_one(), has_cost=True, last_seen_at=NOW))
    steps, real = [], consumer.reconcile_receipts

    class Blobs:
        def put(self, name, data):
            return "file:///dev/null"

    class Lots:
        def in_stock(self, ids):
            steps.append(("lots", list(ids)))
            return [{"variant_id": 1, "lot": "BATCH-7", "quantity": 4}]

    class Pvp:
        def quotes(self, ids):
            from costs.pvp import PvpQuote

            steps.append(("pvp", list(ids)))
            return {1: PvpQuote(D("2.00"), 0, False)}

    monkeypatch.setattr(consumer, "reconcile_receipts", lambda *a: (steps.append(("match", [])), real(*a))[1])
    src = Receipts([{"movement_id": 5, "variant_id": 1, "qty": 4, "reference": "Compra #77", "batch_number": "BATCH-7"},
                    {"movement_id": 6, "variant_id": 9, "qty": 1, "reference": None}])        # 9 was never ordered: nothing to read for it
    with engine.begin() as c:
        out = sync_receipts(c, src, NOW, Blobs(), Lots(), Pvp())
        assert out["cost_requests"] == 1 and D(str(c.execute(select(cost_write_requests.c.median_cost)).scalar_one())) == D("1.00")
    assert steps == [("lots", [1]), ("pvp", [1]), ("match", [])]

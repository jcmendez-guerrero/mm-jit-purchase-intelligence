"""Feature 022, phase 10 (T102 to T105, T107): defective rows and late events never remove or replace good data. Synthetic data only."""

from datetime import UTC, date, datetime, timedelta

import pytest
from classification.run import compute_segments
from db.tables import (
    product_segments,
    products,
    stock_history,
    stock_lots,
    stock_movements,
    stock_snapshots,
    sync_issues,
    variants,
    warehouses,
)
from demand.rebuild import rebuild
from projections.apply import apply_payload
from projections.consumer import consume_once
from projections.status import apply_status
from sqlalchemy import func, select
from test_sync_issues import KINDS, RUN, doc, issue, kind, open_issues

DAY = date(2026, 12, 20)
T = datetime(2026, 12, 20, 2, 0, tzinfo=UTC)
NIGHT = timedelta(days=1)


def apply(engine, kind_, records=(), at=T, **more):
    with engine.begin() as c:
        return apply_payload(c, {"kind": kind_, "records": list(records), "reconciled": True, **more}, at.date(), announced_at=at)


def product(i, **kw):
    return {"id": i, "name": f"Producto {i}", "product_type": "product", **kw}


def variant(i, total=5, **kw):
    return {"id": i, "product_id": 1, "sku": f"SYN-L{i}", "name": "Variante", "is_infinite_stock": False, "total_on_hand": total, **kw}


def lot(vid, qty):
    return {"variant_id": vid, "warehouse_id": 1, "batch_number": "L1", "expiry_date": None, "on_hand": qty}


def movement(i, vid, at, qty, reason="sale_shipment"):
    return {"id": i, "created_at": at, "variant_id": vid, "warehouse_id": 1, "quantity": qty, "reason": reason, "reference_type": "ticket", "reference_id": "1"}


def value(engine, column, *where):
    with engine.connect() as c:
        return c.execute(select(column).where(*where)).scalar()


def state(engine, pid):
    with engine.connect() as c:
        return tuple(c.execute(select(products.c.status, products.c.missed_syncs).where(products.c.external_id == pid)).one())


# --- T102 ------------------------------------------------------------------------------------------------------------------

def test_a_listed_product_with_a_defective_row_is_not_missing(engine):
    apply(engine, "products", [product(1), product(2)])
    apply(engine, "products", [product(1)], T + NIGHT)
    assert state(engine, 2) == ("active", 1)
    for n in range(2, 6):
        apply(engine, "products", [product(1)], T + n * NIGHT, ids_in_review=[2])
    assert state(engine, 2) == ("active", 0)


def test_a_row_nobody_can_identify_proves_no_product_is_gone(engine):
    apply(engine, "products", [product(1), product(2)])
    for n in range(1, 5):
        apply(engine, "products", [product(1)], T + n * NIGHT, rows_without_id=1)
    assert state(engine, 2) == ("active", 0)


# --- T103 ------------------------------------------------------------------------------------------------------------------

def test_a_rejected_movement_stays_listed_until_it_is_read_correctly(engine):
    with engine.begin() as c:
        apply_status(c, doc([issue(9, "malformed_record", "movements", "movement")]))
        later = RUN + NIGHT
        apply_status(c, doc(run=later, kinds=[kind(k, cycle=later - timedelta(minutes=30)) for k in KINDS]))
    assert open_issues(engine) == {("movements", "9", "malformed_record")}
    apply(engine, "movements", [movement(9, 1, "2026-12-01T10:00:00Z", -1)])
    assert open_issues(engine) == set()


# --- T104 ------------------------------------------------------------------------------------------------------------------

def test_one_night_without_a_figure_keeps_the_history_from_the_last_known_stock(engine):
    apply(engine, "products", [product(1)])
    apply(engine, "variants", [variant(10), variant(11)], T)
    apply(engine, "movements", [m for n, v in enumerate((10, 11)) for m in (
        movement(100 + n, v, "2026-12-01T10:00:00Z", 6, "initial_stock"), movement(200 + n, v, "2026-12-10T10:00:00Z", -1),
        movement(300 + n, v, "2026-12-20T10:00:00Z", -2))])                       # sold after the snapshot of day 20
    apply(engine, "variants", [variant(10, 3), variant(11, None)], T + NIGHT)
    with engine.begin() as c:
        rebuild(c)
        compute_segments(c)
        rows = {(r.variant_id, r.day): (r.on_hand_reconstructed, r.reconciled_ok) for r in c.execute(select(stock_history)).all()}
        assert set(c.execute(select(product_segments.c.variant_id)).scalars()) == {10, 11}
    assert rows[(11, DAY)] == rows[(10, DAY)] == (3, True) and rows[(11, date(2026, 12, 19))] == (5, True)


# --- T105 ------------------------------------------------------------------------------------------------------------------

def test_a_late_lots_event_replaces_neither_newer_lots_nor_newer_tax_rates(engine):
    def details(rate):
        return [{"variant_id": 10, "product_id": 1, "price_tax_rate": rate}]

    apply(engine, "products", [product(1)])
    apply(engine, "variants", [variant(10)])
    apply(engine, "lots", [lot(10, 5)], T + NIGHT, variant_details=details("21"))
    apply(engine, "lots", [lot(10, 99), lot(11, 4)], T, variant_details=details("10"))
    assert value(engine, stock_lots.c.quantity, stock_lots.c.variant_id == 10) == 5
    assert value(engine, stock_lots.c.quantity, stock_lots.c.variant_id == 11) == 4             # nothing newer for this one
    assert float(value(engine, products.c.vat_rate, products.c.external_id == 1)) == 21
    apply(engine, "lots", [lot(10, 7)], T + 2 * NIGHT)
    assert value(engine, stock_lots.c.quantity, stock_lots.c.variant_id == 10) == 7


def test_a_late_catalogue_event_changes_no_newer_row_and_counts_nothing_as_missing(engine):
    apply(engine, "warehouses", [{"id": 1, "name": "Nuevo"}], T + NIGHT)
    apply(engine, "products", [product(1, name="Nuevo")], T + NIGHT)
    apply(engine, "variants", [variant(10, 5, name="Nuevo")], T + NIGHT)
    apply(engine, "warehouses", [{"id": 1, "name": "Viejo"}], T)
    apply(engine, "products", [product(2)], T)                                     # the late list does not hold product 1
    apply(engine, "variants", [variant(10, 9, name="Viejo")], T)
    assert value(engine, warehouses.c.name, warehouses.c.external_id == 1) == "Nuevo" and state(engine, 1) == ("active", 0)
    assert value(engine, variants.c.name, variants.c.external_id == 10) == "Nuevo"
    assert value(engine, func.count(stock_snapshots.c.variant_id)) == 1


def test_a_late_product_list_does_not_bring_back_a_product_already_counted_as_missing(engine):
    apply(engine, "products", [product(1), product(2)], T)
    apply(engine, "products", [product(1)], T + 2 * NIGHT)
    apply(engine, "products", [product(1), product(2)], T + NIGHT)
    assert state(engine, 2) == ("active", 1)


def test_movements_are_applied_whatever_the_order_and_the_event_time_decides(engine, bus, blobs, publish):
    apply(engine, "movements", [movement(2, 10, "2026-12-02T10:00:00Z", -1)], T + NIGHT)
    assert apply(engine, "movements", [movement(1, 10, "2026-12-01T10:00:00Z", -1)], T) == 1
    first, second = publish("lots", [lot(10, 9)]), publish("lots", [lot(10, 5)])     # announced in this order, delivered in the other
    assert first["occurred_at"] <= second["occurred_at"]
    queue = bus.queues["inventory-in"]
    bus.queues["inventory-in"] = dict(reversed(list(queue.items())))
    consume_once(engine, bus, blobs)
    assert value(engine, stock_lots.c.quantity, stock_lots.c.variant_id == 10) == 5 and value(engine, func.count(stock_movements.c.external_id)) == 2


# --- T107 ------------------------------------------------------------------------------------------------------------------

def mismatches(engine):
    with engine.connect() as c:
        return c.execute(select(func.count()).select_from(sync_issues).where(sync_issues.c.code == "stock_mismatch", sync_issues.c.resolved_at.is_(None))).scalar()


@pytest.fixture
def compared(engine):
    apply(engine, "products", [product(1)])
    apply(engine, "variants", [variant(10, 5)])
    return engine


def test_unlimited_stock_opens_no_mismatch(compared):
    apply(compared, "variants", [variant(10, 0, is_infinite_stock=True)], T + NIGHT)
    for n in (2, 3):
        apply(compared, "lots", [{"variant_id": 10, "quantity": 0}], T + n * NIGHT)
    assert mismatches(compared) == 0


def test_becoming_unlimited_closes_an_open_mismatch(compared):
    for n in (1, 2):
        apply(compared, "lots", [lot(10, 4)], T + n * NIGHT)
    assert mismatches(compared) == 1
    apply(compared, "variants", [variant(10, 0, is_infinite_stock=True)], T + 3 * NIGHT)
    assert mismatches(compared) == 0

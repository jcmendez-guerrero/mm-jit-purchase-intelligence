"""T043/T044: projections and the inbox consumer, using the synthetic generator's dataset."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from conftest import auth
from db.tables import (
    ALL_WAREHOUSES,
    UNASSIGNED_WAREHOUSE,
    inbox,
    products,
    stock_lots,
    stock_movements,
    stock_snapshots,
    variants,
    warehouses,
)
from generator import generate
from mmi_common.bus import POISON_SUFFIX
from projections.consumer import consume_once
from sqlalchemy import func, select


@pytest.fixture(scope="module")
def data():
    return generate()


def load_reference(engine, bus, blobs, publish, data):
    publish("warehouses", data.warehouses)
    publish("products", [p for p in data.products if p["status"] == "active"])
    publish("variants", [{**v, "total_on_hand": 5} for v in data.variants])
    return consume_once(engine, bus, blobs, batch=10)


def test_reference_data_and_snapshots(engine, bus, blobs, publish, data):
    stats = load_reference(engine, bus, blobs, publish, data)
    assert stats.applied == 3 and stats.failed == stats.rejected == 0
    with engine.connect() as c:
        assert c.execute(select(func.count()).select_from(warehouses)).scalar_one() == len(data.warehouses) + 1  # + unassigned
        assert c.execute(select(warehouses.c.is_unassigned).where(warehouses.c.external_id == UNASSIGNED_WAREHOUSE)).scalar_one()
        assert c.execute(select(func.count()).select_from(variants)).scalar_one() == len(data.variants)
        snap = c.execute(select(stock_snapshots)).first()
        assert snap.warehouse_id == ALL_WAREHOUSES and snap.on_hand == 5 and snap.available == 5
        assert c.execute(select(func.count()).select_from(products)).scalar_one() >= len({v["product_id"] for v in data.variants} & {p["id"] for p in data.products if p["status"] == "active"})


def test_movements_stored_once_with_quarantine_flag_and_decimal_cost(engine, bus, blobs, publish, data):
    load_reference(engine, bus, blobs, publish, data)
    quarantined = {m: ["x"] for m in data.truth["unreferenced_sale_ids"] + data.truth["malformed_expiry_ids"]}
    publish("movements", data.movements, quarantined=quarantined)
    consume_once(engine, bus, blobs)
    with engine.connect() as c:
        assert c.execute(select(func.count()).select_from(stock_movements)).scalar_one() == len(data.movements)
        q = {r for r in c.execute(select(stock_movements.c.external_id).where(stock_movements.c.quarantined)).scalars()}
        assert q == set(quarantined)
        cost = c.execute(select(stock_movements.c.unit_cost).where(stock_movements.c.unit_cost.is_not(None))).scalars().first()
        assert isinstance(cost, Decimal | float) and cost > 0
        raw = c.execute(select(stock_movements.c.created_at_raw).limit(1)).scalar_one()
        assert "T" in raw  # original timestamp string preserved next to the UTC value
        assert c.execute(select(func.count()).select_from(stock_movements).where(stock_movements.c.warehouse_id == UNASSIGNED_WAREHOUSE)).scalar_one() > 0


def test_utc_conversion_uses_madrid_local_time(engine, bus, blobs, publish):
    publish("movements", [{"id": 1, "created_at": "2026-11-04T14:13:15.398297", "variant_id": 1, "warehouse_id": 1,
                           "quantity": 1, "reason": "return_customer"}])
    consume_once(engine, bus, blobs)
    with engine.connect() as c:
        r = c.execute(select(stock_movements.c.created_at_utc, stock_movements.c.created_at_raw)).one()
    assert r.created_at_utc.hour == 13 and r.created_at_raw == "2026-11-04T14:13:15.398297"  # CET = UTC+1


def test_resending_the_same_payload_is_idempotent(engine, bus, blobs, publish, data):
    env = publish("movements", data.movements[:300])
    consume_once(engine, bus, blobs)
    bus.send("inventory-in", env)          # redelivery of the same event_id
    stats = consume_once(engine, bus, blobs)
    assert stats.duplicates == 1 and stats.applied == 0
    publish("movements", data.movements[:300])         # a new event with overlapping rows
    consume_once(engine, bus, blobs)
    with engine.connect() as c:
        assert c.execute(select(func.count()).select_from(stock_movements)).scalar_one() == 300
        assert c.execute(select(func.count()).select_from(inbox)).scalar_one() == 2


def test_checksum_mismatch_is_poisoned_not_applied(engine, bus, blobs, publish):
    publish("warehouses", [{"id": 1, "name": "A"}], tamper=True)
    stats = consume_once(engine, bus, blobs)
    assert stats.rejected == 1 and bus.depth("inventory-in") == 0
    assert bus.depth("inventory-in" + POISON_SUFFIX) == 1
    with engine.connect() as c:
        assert c.execute(select(func.count()).select_from(warehouses)).scalar_one() == 0


def test_a_failing_handler_rolls_back_and_retries(engine, bus, blobs, publish):
    publish("movements", [{"id": 1, "created_at": "2026-03-01T10:00:00", "variant_id": 1, "warehouse_id": 1, "quantity": 1,
                           "reason": "purchase_receipt"}, {"id": 2, "variant_id": None, "quantity": "x", "reason": "r", "created_at": "x"}])
    stats = consume_once(engine, bus, blobs)
    assert stats.failed == 1
    with engine.connect() as c:
        assert c.execute(select(func.count()).select_from(stock_movements)).scalar_one() == 0   # nothing half-applied
        assert c.execute(select(func.count()).select_from(inbox)).scalar_one() == 0            # registration rolled back
    assert bus.depth("inventory-in") == 1                                            # still queued for retry


def test_unknown_kind_is_not_silently_ignored(engine, bus, blobs, publish):
    publish("mystery", [])
    assert consume_once(engine, bus, blobs).failed == 1


def test_local_blob_reader_roundtrip(tmp_path):
    from mmi_common.blobs import FileBlobs

    p = Path(tmp_path / "x.json")
    p.write_text(json.dumps({"a": 1}))
    assert json.loads(FileBlobs(tmp_path).get(p.as_uri())) == {"a": 1}


# --- feature 022 (T025): documented ERP fields and stock rules -------------------------------------------------------

def _apply(engine, kind, records, day=None, **doc):
    from datetime import date

    from projections.apply import apply_payload
    with engine.begin() as c:
        return apply_payload(c, {"kind": kind, "records": records, **doc}, day or date(2026, 12, 20))


def _issues(engine, open_only=True):
    from db.tables import sync_issues
    with engine.connect() as c:
        rows = c.execute(select(sync_issues)).all()
    return {(r.kind, r.external_id, r.code): r for r in rows if not open_only or r.resolved_at is None}


def _variant(vid=500, **kw):
    return {"id": vid, "product_id": 50, "sku": f"SYN-{vid}", "name": "Variante sintética", "is_infinite_stock": False, "total_on_hand": 7, **kw}


def test_documented_product_and_stock_fields_are_stored(engine):
    _apply(engine, "products", [{"id": 50, "name": "Producto sintético", "product_type": "product", "unit_of_measure": "ud", "brand": "Marca S", "category": "Familia S"}])
    _apply(engine, "variants", [_variant(total_reserved=2, total_allocated=1, total_available=4)])
    with engine.connect() as c:
        p = c.execute(select(products).where(products.c.external_id == 50)).one()
        snap = c.execute(select(stock_snapshots).where(stock_snapshots.c.variant_id == 500)).one()
    assert (p.product_type, p.unit_of_measure, p.brand, p.family) == ("product", "ud", "Marca S", "Familia S")
    assert (snap.on_hand, snap.reserved, snap.allocated, snap.available) == (7, 2, 1, 4)


def test_absent_values_keep_what_is_stored_and_allocated_stays_null(engine):
    _apply(engine, "products", [{"id": 50, "name": "P", "product_type": "product", "unit_of_measure": "ud", "brand": "Marca S"}])
    _apply(engine, "variants", [_variant(pack_size=6, uom="caja")])
    _apply(engine, "products", [{"id": 50, "name": "P", "product_type": "product"}])
    _apply(engine, "variants", [_variant()])
    with engine.connect() as c:
        p = c.execute(select(products).where(products.c.external_id == 50)).one()
        v = c.execute(select(variants).where(variants.c.external_id == 500)).one()
        snap = c.execute(select(stock_snapshots).where(stock_snapshots.c.variant_id == 500)).one()
    assert (p.unit_of_measure, p.brand, v.pack_size, v.uom) == ("ud", "Marca S", 6, "caja")
    assert snap.allocated is None


def test_an_unlimited_variant_gets_no_snapshot(engine):
    _apply(engine, "variants", [_variant(is_infinite_stock=True, total_on_hand=0)])
    with engine.connect() as c:
        assert c.execute(select(variants.c.is_infinite_stock)).scalar_one() is True
        assert c.execute(select(func.count()).select_from(stock_snapshots)).scalar_one() == 0


def test_a_missing_total_writes_no_snapshot_and_opens_missing_stock_until_a_total_arrives(engine):
    _apply(engine, "variants", [_variant(total_on_hand=None)])
    with engine.connect() as c:
        assert c.execute(select(func.count()).select_from(stock_snapshots)).scalar_one() == 0
    assert ("variants", "500", "missing_stock") in _issues(engine)
    _apply(engine, "variants", [_variant()])
    assert ("variants", "500", "missing_stock") not in _issues(engine)


def test_negative_stock_is_kept_as_reported_and_flagged(engine):
    _apply(engine, "variants", [_variant(total_on_hand=-3)])
    with engine.connect() as c:
        assert c.execute(select(stock_snapshots.c.on_hand)).scalar_one() == -3
    assert ("variants", "500", "negative_stock") in _issues(engine)
    _apply(engine, "variants", [_variant(total_on_hand=1)])
    assert ("variants", "500", "negative_stock") not in _issues(engine)


def test_lots_are_replaced_only_for_variants_whose_detail_arrived(engine):
    from db.tables import stock_lots
    lot = {"warehouse_id": 1, "batch_number": "L-A", "expiry_date": "2027-06-30", "on_hand": 3, "reserved": 1, "available": 2}
    _apply(engine, "lots", [{"variant_id": 500, **lot}, {"variant_id": 501, **lot}])
    _apply(engine, "lots", [{"variant_id": 500, **lot, "batch_number": "L-B"}])
    with engine.connect() as c:
        rows = {(r.variant_id, r.batch_number, r.quantity) for r in c.execute(select(stock_lots)).all()}
        wh = c.execute(select(stock_snapshots).where(stock_snapshots.c.variant_id == 500, stock_snapshots.c.warehouse_id == 1)).one()
    assert rows == {(500, "L-B", 3), (501, "L-A", 3)}
    assert (wh.on_hand, wh.reserved, wh.available) == (3, 1, 2)


def test_stock_mismatch_is_hidden_after_one_difference_listed_after_two_and_closed_by_a_match(engine):
    from datetime import date, timedelta
    day = date(2026, 12, 20)
    _apply(engine, "variants", [_variant(total_on_hand=5)], day)
    level = {"variant_id": 500, "warehouse_id": 1, "batch_number": None, "expiry_date": None, "on_hand": 4}
    _apply(engine, "lots", [level], day)
    first = _issues(engine)[("lots", "500", "stock_mismatch")]
    assert first.confirmed_at is None
    _apply(engine, "lots", [level], day + timedelta(days=1))
    assert _issues(engine)[("lots", "500", "stock_mismatch")].confirmed_at is not None
    _apply(engine, "lots", [{**level, "on_hand": 5}], day + timedelta(days=2))
    assert ("lots", "500", "stock_mismatch") not in _issues(engine)


def test_the_product_vat_rate_comes_from_variant_details_only_when_all_variants_agree(engine):
    """Feature 022 (T060): inventory keeps the ERP rate only; disagreeing variants, or no details, leave it unchanged."""
    _apply(engine, "products", [{"id": 50, "name": "Producto sintético"}, {"id": 51, "name": "Producto sintético 2"}])

    def rate(pid):
        with engine.connect() as c:
            return c.execute(select(products.c.vat_rate).where(products.c.external_id == pid)).scalar_one()

    def detail(vid, pid, r):
        return {"variant_id": vid, "product_id": pid, "sku": f"SYN-{vid}", "name": "V", "price_tax_rate": r, "cost_tax_rate": r}

    _apply(engine, "lots", [], variant_details=[detail(500, 50, "21"), detail(501, 50, "21"), detail(510, 51, "21")])
    assert rate(50) == Decimal("21") and rate(51) == Decimal("21")
    _apply(engine, "lots", [], variant_details=[detail(500, 50, "10"), detail(501, 50, "21")])     # disagree: unchanged
    _apply(engine, "lots", [])                                                                  # none sent: unchanged
    assert rate(50) == Decimal("21") and rate(51) == Decimal("21")


def test_a_negative_level_is_kept_and_flagged_even_when_the_total_is_positive(engine):
    """Feature 022 (T089): never dropped in silence; the issue closes when no level is negative."""
    _apply(engine, "variants", [{"id": 500, "product_id": 50, "sku": "SYN-500", "name": "V", "total_on_hand": 3}])
    good = {"variant_id": 500, "warehouse_id": 1, "on_hand": 5, "reserved": 0, "available": 5}
    bad = {"variant_id": 500, "warehouse_id": 2, "on_hand": -2, "reserved": 0, "available": -2}
    _apply(engine, "lots", [good, bad])
    with engine.connect() as c:
        lots = {r.warehouse_id: r.quantity for r in c.execute(select(stock_lots)).all()}
        snaps = {r.warehouse_id: (r.on_hand, r.available) for r in c.execute(select(stock_snapshots)).all()}
    assert lots == {1: 5, 2: -2} and snaps == {ALL_WAREHOUSES: (3, 3), 1: (5, 5), 2: (-2, -2)}
    found = _issues(engine)
    assert found[("lots", "500", "negative_stock")].confirmed_at is not None and ("lots", "500", "stock_mismatch") not in found
    _apply(engine, "lots", [good, {**bad, "on_hand": 0, "available": 0}])
    assert ("lots", "500", "negative_stock") not in _issues(engine)


def test_the_stock_export_keeps_negative_lots_out_of_the_purchase_inputs(client, engine):
    _apply(engine, "variants", [{"id": 500, "product_id": 50, "sku": "SYN-500", "name": "V", "total_on_hand": 3}])
    _apply(engine, "lots", [{"variant_id": 500, "warehouse_id": 1, "on_hand": 5}, {"variant_id": 500, "warehouse_id": 2, "on_hand": -2}])
    [v] = client.get("/export/stock", headers=auth()).json()["variants"]
    assert v["on_hand"] == 3 and [x["quantity"] for x in v["lots"]] == [5]


def test_the_vat_rate_waits_for_agreement_with_variants_of_earlier_batches(engine):
    """Feature 022 (T097): variants 500 and 501 of one product arrive in different batches."""
    _apply(engine, "variants", [{"id": v, "product_id": 50, "sku": f"SYN-{v}", "name": "V", "total_on_hand": 1} for v in (500, 501)])

    def send(vid, rate):
        _apply(engine, "lots", [], variant_details=[{"variant_id": vid, "product_id": 50, "price_tax_rate": rate}])
        with engine.connect() as c:
            return c.execute(select(products.c.vat_rate).where(products.c.external_id == 50)).scalar_one()

    assert send(500, "21") == Decimal("21")
    assert send(501, "10") == Decimal("21")                 # disagrees with the earlier batch: unchanged
    assert send(500, None) == Decimal("21")                 # none sent: the last rate of the variant is kept, so they still disagree
    assert send(500, "10") == Decimal("10")                 # now both agree

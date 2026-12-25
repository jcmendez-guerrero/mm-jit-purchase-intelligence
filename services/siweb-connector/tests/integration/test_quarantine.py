"""T032: quarantine cases (malformed expiry, missing warehouse, unreferenced sale) from the synthetic dataset."""

from mapping.quality import check_lot, check_movement
from siweb_mock.state import MockConfig


def all_movements(make_reader):
    reader, app = make_reader(MockConfig())
    rows = [r for _, _, page in reader.pages("/api/public/inventory/movements") for r in page]
    return rows, app.state.mock.data.truth


def test_unreferenced_sales_are_quarantined_not_stored(make_reader):
    rows, truth = all_movements(make_reader)
    quarantined = {r["id"] for r in rows if (res := check_movement(r)).movement is None
                   and any(i.code == "unreferenced_sale" for i in res.issues)}
    assert quarantined == set(truth["unreferenced_sale_ids"])


def test_malformed_expiry_is_quarantined(make_reader):
    rows, truth = all_movements(make_reader)
    bad = {r["id"] for r in rows if any(i.code == "malformed_expiry" for i in check_movement(r).issues)}
    assert bad == set(truth["malformed_expiry_ids"])


def test_missing_warehouse_is_stored_as_unassigned_and_flagged(make_reader):
    rows, _ = all_movements(make_reader)
    nulls = [r for r in rows if r["warehouse_id"] is None and r["reason"] != "sale_shipment"]
    assert nulls
    for r in nulls:
        res = check_movement(r)
        flagged = [i for i in res.issues if i.code == "warehouse_unassigned"]
        assert flagged and not flagged[0].blocking
        if res.movement:
            assert res.movement.warehouse_id == 0


def test_no_record_vanishes_every_movement_is_stored_or_has_an_issue(make_reader):
    rows, _ = all_movements(make_reader)
    for r in rows:
        res = check_movement(r)
        assert res.movement is not None or any(i.blocking for i in res.issues)


def test_malformed_lot_expiry_is_flagged():
    assert check_lot({"id": 1, "expiry_date": "31/02/2027x"})[0].code == "malformed_expiry"
    assert check_lot({"id": 1, "expiry_date": "2027-06-20"}) == []
    assert check_lot({"id": 1, "expiry_date": None}) == []


# --- feature 022 (T046) -----------------------------------------------------------------------------------------------

DOCUMENTED = ("purchase_receipt", "sale_shipment", "adjustment_positive", "adjustment_negative", "transfer_out", "transfer_in",
              "production_consumption", "production_output", "return_customer", "return_supplier", "damage", "theft", "expiry",
              "count_adjustment", "initial_stock")


def movement(**kw):
    return {"id": 1, "created_at": "2026-12-01T10:00:00Z", "variant_id": 5, "product_id": 5, "warehouse_id": 1, "quantity": -1,
            "reason": "adjustment_negative", "reference_type": "ticket", "reference_id": "123", "reference_number": "T-1", **kw}


def test_each_of_the_15_documented_reasons_is_accepted():
    from mapping.quality import DOCUMENTED_REASONS
    assert set(DOCUMENTED_REASONS) == set(DOCUMENTED) and len(DOCUMENTED) == 15
    for reason in DOCUMENTED:
        res = check_movement(movement(reason=reason))
        assert res.movement is not None and not [i for i in res.issues if i.code == "unknown_reason"], reason


def test_an_unknown_reason_goes_to_review_and_stays_out_of_demand():
    res = check_movement(movement(reason="sale_online"))
    assert res.movement is None and [(i.code, i.blocking) for i in res.issues] == [("unknown_reason", True)]


def test_a_text_document_identifier_is_kept_unchanged():
    for ref in ("TCK-000123", "000123"):
        res = check_movement(movement(reason="sale_shipment", reference_id=ref))
        assert res.movement is not None and res.movement.reference_id == ref


def test_the_planted_text_identifier_reaches_the_stored_payload_unchanged(make_reader, engine, store):
    import json

    from sync.runner import MovementSync
    reader, app = make_reader(MockConfig())
    MovementSync(reader, engine, store).run()
    ids = set(app.state.mock.data.truth["text_reference_ids"])
    stored = [r for _, data in _payloads(store) for r in json.loads(data)["records"] if r["id"] in ids]
    assert stored and all(isinstance(r["reference_id"], str) and r["reference_id"].startswith("TCK-") for r in stored)


def _payloads(store):
    return [(p, p.read_bytes()) for p in store.root.rglob("*.json")]

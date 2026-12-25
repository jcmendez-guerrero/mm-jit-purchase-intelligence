"""Feature 022: schemas of the ERP collection status, the issue list and the changed service reads. Synthetic payloads only."""

import json
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[1]
KINDS = ["warehouses", "products", "variants", "movements", "lots", "supplier_costs"]


def load(path: str) -> dict:
    return json.loads((ROOT / path).read_text())


def errors(schema: dict, doc: object) -> list:
    return list(jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker()).iter_errors(doc))


STATUS = load("events/siweb.sync.status.v1.schema.json")["$defs"]["payload"]
COMPLETED = load("events/siweb.sync.completed.v1.schema.json")["$defs"]["payload"]
ISSUES = load("dto/sync_issues_page.v1.schema.json")
STOCK = load("dto/stock_export.v1.schema.json")
RECEIPTS = load("dto/receipts_export.v1.schema.json")
SKU = load("dto/dashboard_sku.v1.schema.json")


def kind(name: str, **over: object) -> dict:
    return {"kind": name, "state": "partial", "reason": "budget", "last_success_at": None, "cycle_started_at": "2026-12-20T00:05:00Z",
            "processed": 40, "expected": 120, "stored": 39, "known": 0, "in_review": 1, "first_load_done": False, **over}


def status(**over: object) -> dict:
    return {"run_at": "2026-12-20T02:10:00Z", "part": 1, "parts": 1, "kinds": [kind(k) for k in KINDS],
            "issues": [{"kind": "lots", "entity": "variant", "external_id": "42", "variant_id": 42, "code": "unusable_stock_detail"}], **over}


def test_status_event_is_valid():
    assert errors(STATUS, status()) == []


def test_status_lists_all_six_kinds():
    assert errors(STATUS, status(kinds=[kind(k) for k in KINDS[:5]])) != []


def test_status_issues_are_capped_at_500_per_part():
    issue = {"kind": "variants", "entity": "variant", "external_id": "-", "code": "malformed_record"}
    assert errors(STATUS, status(issues=[issue] * 500)) == []
    assert errors(STATUS, status(issues=[issue] * 501)) != []


@pytest.mark.parametrize("field,value", [("note", "texto libre"), ("name", "Producto"), ("price", "1.00")])
def test_status_issue_carries_no_names_values_or_text(field, value):
    issue = {"kind": "lots", "entity": "variant", "external_id": "42", "code": "missing_stock", field: value}
    assert errors(STATUS, status(issues=[issue])) != []


def test_status_external_id_is_a_number_or_dash_only():
    issue = {"kind": "lots", "entity": "variant", "external_id": "ABC-1", "code": "missing_stock"}
    assert errors(STATUS, status(issues=[issue])) != []


def test_status_reason_is_a_fixed_code():
    assert errors(STATUS, status(kinds=[kind(k, reason="ConnectionError: host x") for k in KINDS])) != []


def test_completed_payload_accepts_the_new_optional_fields():
    doc = {"run_id": "8c0f5f5e-6b4f-4f0e-9a51-6a1f4f6d2b11", "kind": "lots", "reconciled": True, "counts_stored": 1,
           "records": [{"variant_id": 1, "warehouse_id": 1, "on_hand": 3}],
           "variant_details": [{"variant_id": 1, "product_id": 2, "sku": "SYN-1", "name": "Sintético", "price_tax_rate": "21", "cost_tax_rate": "21.00"}]}
    assert errors(COMPLETED, doc) == []
    assert errors(COMPLETED, {**doc, "kind": "supplier_costs", "products_read": [2, 3]}) == []
    assert errors(COMPLETED, {k: doc[k] for k in ("run_id", "kind", "reconciled", "counts_stored")}) == []


def test_completed_payload_may_announce_the_rows_in_review():
    doc = {"run_id": "8c0f5f5e-6b4f-4f0e-9a51-6a1f4f6d2b11", "kind": "products", "reconciled": True, "counts_stored": 0}
    assert errors(COMPLETED, {**doc, "ids_in_review": [7], "rows_without_id": 1}) == []
    assert errors(COMPLETED, {**doc, "ids_in_review": ["Producto"]}) != []


def test_a_rejected_movement_is_a_valid_issue_in_the_event_and_the_page():
    issue = {"kind": "movements", "entity": "movement", "external_id": "12", "variant_id": 3, "code": "malformed_record"}
    assert errors(STATUS, status(issues=[issue])) == []
    item = {"sku": "SYN-001", "kind": "movements", "entity": "movement", "code": "malformed_record",
            "first_seen_at": "2026-12-20T02:00:00Z", "last_seen_at": "2026-12-20T02:00:00Z"}
    assert errors(ISSUES, {"total": 1, "items": [item]}) == []


def test_issue_page_names_products_by_sku_only():
    item = {"sku": "SYN-001", "kind": "lots", "entity": "variant", "code": "missing_stock",
            "first_seen_at": "2026-12-20T02:00:00Z", "last_seen_at": "2026-12-21T02:00:00Z"}
    assert errors(ISSUES, {"total": 1, "items": [item]}) == []
    assert errors(ISSUES, {"total": 1, "items": [{**item, "sku": None, "entity": "warehouse"}]}) == []
    assert errors(ISSUES, {"total": 1, "items": [{**item, "variant_id": 9001}]}) != []


def variant(**over: object) -> dict:
    return {"variant_id": 1, "product_id": 2, "sku": "SYN-1", "name": None, "pack_size": None, "status": "active", "on_hand": 4, "available": 4,
            "as_of": "2026-12-20", "lots": [{"warehouse_id": 1, "batch_number": None, "quantity": 4, "expiry_date": None}],
            "segment": None, "clinical_critical": False, "service_level": "0.95", **over}


def test_stock_export_requires_the_snapshot_date_of_each_variant():
    assert errors(STOCK, {"snapshot_date": "2026-12-20", "count": 1, "variants": [variant()]}) == []
    v = variant()
    del v["as_of"]
    assert errors(STOCK, {"snapshot_date": "2026-12-20", "count": 1, "variants": [v]}) != []


def test_receipt_reference_is_text():
    row = {"movement_id": 1, "variant_id": 1, "qty": 2, "reference": "ALB-2026/7", "batch_number": None}
    assert errors(RECEIPTS, {"receipts": [row]}) == []
    assert errors(RECEIPTS, {"receipts": [{**row, "reference": None}]}) == []
    assert errors(RECEIPTS, {"receipts": [{**row, "reference": 7}]}) != []


def test_sku_detail_may_say_unlimited():
    assert SKU["properties"]["is_infinite_stock"]["type"] == "boolean"
    assert "is_infinite_stock" not in SKU["required"]


COSTS = load("dto/cost_list.v1.schema.json")
COST_ROW = {"id": "c-1", "product_id": 1, "supplier_id": "s-1", "variant_id": None, "version": 2, "cost_net": "10.0000", "cost_with_recargo": "10.5200",
            "recargo_rate": "0.0520", "source": "siweb_product_supplier", "verified_at": "2026-12-20T01:00:00+00:00", "status": "ok", "lead_time_days": 3,
            "min_order_qty": None, "pack_size": None, "supplier_reference": "REF-SYN-1", "is_preferred": True, "link_removed_at": None}


def test_the_cost_list_carries_the_erp_link_details():
    """T066: GET /costs returns reference, preferred mark and removal time; a row without them does not validate."""
    assert errors(COSTS, [COST_ROW, {**COST_ROW, "link_removed_at": "2026-12-21T01:00:00+00:00", "sku": "SYN-1"}]) == []
    none = dict.fromkeys(("id", "version", "cost_net", "cost_with_recargo", "recargo_rate", "verified_at"))
    assert errors(COSTS, [{**COST_ROW, **none, "status": "missing_cost"}]) == []       # T094: a link without a cost, shown as missing
    assert errors(COSTS, [{k: v for k, v in COST_ROW.items() if k != "is_preferred"}])
    assert errors(COSTS, [{**COST_ROW, "supplier_cif": "A00000000"}])                  # nothing outside the table

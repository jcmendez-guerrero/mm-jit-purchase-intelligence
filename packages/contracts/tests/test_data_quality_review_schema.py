"""MMI-13 (spec 019): the data-quality review list names each product by its SKU, or null; variant_id is service-to-service only. Synthetic payloads only."""

import json
from pathlib import Path

import jsonschema

SCHEMA = json.loads((Path(__file__).resolve().parents[1] / "dto" / "data_quality_review.v1.schema.json").read_text())
ITEM = {"id": 7, "variant_id": 9001, "sku": "SYN-001", "reason": "sale_shipment", "quantity": -1,
        "created_at": "2026-11-05T10:00:00Z", "codes": ["unreferenced_sale"]}


def errors(doc: dict) -> list:
    return list(jsonschema.Draft202012Validator(SCHEMA).iter_errors(doc))


def page(*items: dict) -> dict:
    return {"count": len(items), "items": list(items)}


def test_an_item_with_a_sku_is_valid():
    assert errors(page(ITEM)) == []


def test_a_null_sku_is_valid():
    assert errors(page({**ITEM, "sku": None})) == []


def test_the_sku_is_required_and_never_empty():
    assert errors(page({k: v for k, v in ITEM.items() if k != "sku"})) != []
    assert errors(page({**ITEM, "sku": ""})) != []


def test_the_browser_shape_without_variant_id_is_valid():
    assert errors(page({k: v for k, v in ITEM.items() if k != "variant_id"})) == []


def test_unknown_fields_are_refused():
    assert errors(page({**ITEM, "movement_reason_raw": "sale_shipment"})) != []
    assert errors({**page(ITEM), "extra": 1}) != []


def test_an_empty_list_is_valid():
    assert errors(page()) == []


def test_an_empty_reason_is_valid():
    # the projection stores str(reason), which can be empty; the screen shows "—" (Agent 00 review, PR 35)
    assert errors(page({**ITEM, "reason": ""})) == []

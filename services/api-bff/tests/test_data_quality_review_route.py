"""MMI-13 (spec 019): the review list reaches the browser with each SKU (or null), never the internal variant id, and matches data_quality_review.v1. Synthetic values only."""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import jsonschema
from fastapi.testclient import TestClient
from routes.api import get_inventory_client
from tests_support import headers_for

SCHEMA = json.loads((Path(__file__).resolve().parents[3] / "packages" / "contracts" / "dto" / "data_quality_review.v1.schema.json").read_text())
FROM_INVENTORY = {"count": 2, "items": [
    {"id": 11, "variant_id": 1, "sku": "SYN-1", "reason": "sale_shipment", "quantity": -1, "created_at": "2026-10-03 10:00:00+00:00", "codes": ["unreferenced_sale"]},
    {"id": 12, "variant_id": 2, "sku": None, "reason": "sale_shipment", "quantity": -2, "created_at": "2026-10-03 11:00:00+00:00", "codes": []},
]}


def test_the_browser_gets_the_sku_and_never_the_variant_id():
    from main import app

    inv = AsyncMock()
    inv.get_review_items.return_value = FROM_INVENTORY
    app.dependency_overrides[get_inventory_client] = lambda: inv
    try:
        res = TestClient(app).get("/api/data-quality/import-errors", headers=headers_for("viewer-1", ["viewer"]))
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 200
    body = res.json()
    assert [i["sku"] for i in body["items"]] == ["SYN-1", None]
    assert "variant_id" not in res.text
    assert list(jsonschema.Draft202012Validator(SCHEMA).iter_errors(body)) == []


ISSUES_SCHEMA = json.loads((Path(__file__).resolve().parents[3] / "packages" / "contracts" / "dto" / "sync_issues_page.v1.schema.json").read_text())


def test_the_sync_issue_list_passes_paging_through_and_matches_its_contract():
    """Feature 022 (T030): catalogue and stock problems, by SKU, with paging; any signed-in role may read them."""
    from main import app

    inv = AsyncMock()
    inv.get_sync_issues.return_value = {"total": 3, "items": [
        {"sku": "SYN-1", "kind": "lots", "entity": "variant", "code": "unusable_stock_detail",
         "first_seen_at": "2026-12-20T02:30:00+00:00", "last_seen_at": "2026-12-20T02:30:00+00:00"}]}
    app.dependency_overrides[get_inventory_client] = lambda: inv
    try:
        client = TestClient(app)
        res = client.get("/api/data-quality/sync-issues?limit=1&offset=2", headers=headers_for("viewer-1", ["viewer"]))
        too_many = client.get("/api/data-quality/sync-issues?limit=500", headers=headers_for("viewer-1", ["viewer"]))
        anonymous = client.get("/api/data-quality/sync-issues")
    finally:
        app.dependency_overrides.clear()
    assert res.status_code == 200 and list(jsonschema.Draft202012Validator(ISSUES_SCHEMA).iter_errors(res.json())) == []
    assert inv.get_sync_issues.await_args.kwargs["limit"] == 1 and inv.get_sync_issues.await_args.kwargs["offset"] == 2
    assert too_many.status_code == 422 and anonymous.status_code == 401

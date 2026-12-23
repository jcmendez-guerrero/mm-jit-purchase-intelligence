"""Feature 022 (T029): the run status event fills sync_status and sync_issues; the issue list names products by SKU only."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jsonschema
import pytest
from conftest import auth
from db.tables import products, sync_issues, sync_status, variants
from projections.apply import apply_payload
from projections.status import apply_status
from sqlalchemy import insert, select

SCHEMA = json.loads((Path(__file__).resolve().parents[3] / "packages/contracts/dto/sync_issues_page.v1.schema.json").read_text())
RUN = datetime(2026, 12, 20, 2, 30, tzinfo=UTC)
KINDS = ("warehouses", "products", "variants", "movements", "lots", "supplier_costs")


def kind(name, state="committed", cycle=None, **kw):
    return {"kind": name, "state": state, "reason": None, "last_success_at": RUN.isoformat() if state == "committed" else None,
            "cycle_started_at": (cycle or RUN - timedelta(minutes=20)).isoformat(), "processed": 10, "expected": 10, "stored": 9,
            "known": 0, "in_review": 1, "first_load_done": True, **kw}


def doc(issues=(), run=RUN, part=1, parts=1, kinds=None):
    return {"run_at": run.isoformat(), "part": part, "parts": parts, "kinds": kinds or [kind(k) for k in KINDS], "issues": list(issues)}


def issue(ext, code="unusable_stock_detail", k="lots", entity="variant"):
    out = {"kind": k, "entity": entity, "external_id": str(ext), "code": code}
    if entity == "variant" and ext != "-":
        out["variant_id"] = int(ext)
    return out


def apply(engine, d):
    with engine.begin() as c:
        apply_status(c, d)


def open_issues(engine):
    with engine.connect() as c:
        return {(r.kind, r.external_id, r.code) for r in c.execute(select(sync_issues).where(sync_issues.c.resolved_at.is_(None))).all()}


@pytest.fixture
def catalogue(engine):
    with engine.begin() as c:
        c.execute(insert(products).values(external_id=70, name="P", status="active", missed_syncs=0))
        c.execute(insert(variants).values([{"external_id": v, "product_id": 70, "sku": f"SYN-I{v}", "name": "V"} for v in (700, 701, 702)]))
    return engine


def test_status_rows_are_replaced_and_an_older_event_is_ignored(engine):
    apply(engine, doc(kinds=[kind(k, "partial", reason="budget") if k == "lots" else kind(k) for k in KINDS]))
    apply(engine, doc(run=RUN - timedelta(days=1), kinds=[kind(k, "failed", reason="error") for k in KINDS]))
    with engine.connect() as c:
        rows = {r.kind: r for r in c.execute(select(sync_status)).all()}
    assert set(rows) == set(KINDS) and (rows["lots"].state, rows["lots"].reason) == ("partial", "budget")
    assert rows["products"].state == "committed" and rows["products"].first_load_done


def test_parts_of_one_run_are_all_kept_in_any_order(engine, catalogue):
    apply(engine, doc([issue(701)], part=2, parts=2))
    apply(engine, doc([issue(700)], part=1, parts=2))
    assert open_issues(engine) == {("lots", "700", "unusable_stock_detail"), ("lots", "701", "unusable_stock_detail")}


def test_a_good_record_of_the_same_item_resolves_its_issue(engine, catalogue):
    apply(engine, doc([issue(700)]))
    with engine.begin() as c:
        apply_payload(c, {"kind": "lots", "records": [{"variant_id": 700, "quantity": 0}]}, RUN.date())
    assert open_issues(engine) == set()


def test_a_later_complete_cycle_resolves_deleted_items_and_records_without_identifier(engine, catalogue):
    apply(engine, doc([issue(702, "detail_not_found"), issue("-", "malformed_record", "products", "product")]))
    later = RUN + timedelta(days=1)
    apply(engine, doc(run=later, kinds=[kind(k, cycle=later - timedelta(minutes=30)) for k in KINDS]))
    assert open_issues(engine) == set()


def test_a_partial_cycle_resolves_nothing(engine, catalogue):
    apply(engine, doc([issue(702, "detail_not_found")]))
    later = RUN + timedelta(days=1)
    apply(engine, doc(run=later, kinds=[kind(k, "partial", cycle=later - timedelta(minutes=30)) for k in KINDS]))
    assert open_issues(engine) == {("lots", "702", "detail_not_found")}


def test_a_discontinued_product_closes_its_issues(engine, catalogue):
    apply(engine, doc([issue(700)]))
    with engine.begin() as c:
        for _ in range(3):
            apply_payload(c, {"kind": "products", "records": [], "reconciled": True}, RUN.date())
    assert open_issues(engine) == set()


def test_the_list_shows_skus_only_pages_and_hides_unconfirmed_mismatches(client, engine, catalogue):
    apply(engine, doc([issue(700), issue(701, "malformed_expiry"), issue("-", "malformed_record", "products", "product")]))
    with engine.begin() as c:
        c.execute(insert(sync_issues).values(kind="lots", entity="variant", external_id="702", code="stock_mismatch", variant_id=702,
                                             first_seen_at=RUN, last_seen_at=RUN, confirmed_at=None))
    body = client.get("/sync-issues", headers=auth()).json()
    jsonschema.validate(body, SCHEMA, cls=jsonschema.Draft202012Validator)
    assert body["total"] == 3 and {i["sku"] for i in body["items"]} == {"SYN-I700", "SYN-I701", None}
    assert "70" not in json.dumps(body).replace("SYN-I70", "")                  # no variant or product ids
    page = client.get("/sync-issues?limit=2&offset=2", headers=auth()).json()
    assert page["total"] == 3 and len(page["items"]) == 1
    assert client.get("/sync-issues").status_code == 401
    assert client.get("/sync-issues?limit=201", headers=auth()).status_code == 422

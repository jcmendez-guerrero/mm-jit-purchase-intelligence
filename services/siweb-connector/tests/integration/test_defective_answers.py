"""Feature 022, phase 9 (T088, T090 to T092, T095, T096): defective ERP answers are never read as "nothing there". Synthetic data only."""

import json

import httpx
import pytest
from client.reader import SiwebError
from contract.check import run_check
from contract.shapes import judge
from db.tables import contract_checks, raw_payload_index, sync_checkpoints, sync_runs
from sqlalchemy import select
from sync.per_item import PerItemSync
from sync.runner import MovementSync
from sync.snapshot import SnapshotSync


def answer(reader, part, fn):
    """Replace the answers whose path ends with ``part``; ``fn`` gets the original response and returns another (or raises)."""
    original = reader.http.get

    def get(url, **kw):
        res = original(url, **kw)
        return fn(res) if httpx.URL(str(url)).path.endswith(part) else res
    reader.http.get = get


def body(change):
    return lambda res: httpx.Response(res.status_code, json=change(res.json()), request=res.request)


def without_data(b):
    return {("items" if k == "data" else k): v for k, v in b.items()}


def docs(engine, store):
    with engine.connect() as c:
        return [json.loads(store.get(r.blob_uri)) for r in c.execute(select(raw_payload_index).order_by(raw_payload_index.c.fetched_at)).all()]


def cursor(engine, kind):
    with engine.connect() as c:
        return c.execute(select(sync_checkpoints.c.backfill_cursor).where(sync_checkpoints.c.kind == kind)).scalar()


def runs(engine):
    with engine.connect() as c:
        return [r.status for r in c.execute(select(sync_runs)).all()]


# --- T088: an answer without its list ------------------------------------------------------------------------------------

@pytest.mark.parametrize("change", [without_data, lambda b: {**b, "data": None}, lambda b: {**b, "data": {}}, lambda b: [1]])
@pytest.mark.parametrize(("part", "make"), [
    ("/movements", lambda r, e, s: MovementSync(r, e, s)), ("/products", lambda r, e, s: SnapshotSync(r, e, s, "products")),
    ("/variants", lambda r, e, s: PerItemSync(r, e, s, "lots")), ("/suppliers", lambda r, e, s: PerItemSync(r, e, s, "supplier_costs"))])
def test_a_list_answer_without_its_list_is_drift_and_announces_nothing(make_reader, engine, store, part, make, change):
    reader, _ = make_reader()
    answer(reader, part, body(change))
    res = make(reader, engine, store).run()
    assert (res.status, res.reason) == ("failed", "contract_drift") and docs(engine, store) == []


def test_an_empty_supplier_list_still_counts_as_read_but_a_defective_one_does_not(make_reader, engine, store):
    reader, app = make_reader()
    pids = sorted(p["id"] for p in app.state.mock.data.products)
    row = {"contact_id": 1, "supplier_name": "Proveedor sintético", "purchase_cost_cents": 100}
    answer(reader, f"/products/{pids[0]}/suppliers", body(lambda b: {**b, "data": []}))
    answer(reader, f"/products/{pids[1]}/suppliers", body(without_data))
    answer(reader, f"/products/{pids[2]}/suppliers", body(lambda b: {**b, "data": [row, {**row, "contact_id": 2, "purchase_cost_cents": "n/d"}]}))
    res = PerItemSync(reader, engine, store, "supplier_costs").run()
    [doc] = docs(engine, store)
    assert pids[0] in doc["products_read"] and not {pids[1], pids[2]} & set(doc["products_read"])       # their links cannot be marked removed
    assert [r["contact_id"] for r in doc["records"] if r["product_id"] == pids[2]] == [1]                  # the good row is kept
    assert {(i["entity"], i["external_id"], i["code"]) for i in res.issues} >= {("product", str(pids[1]), "malformed_record"), ("supplier_link", "2", "malformed_record")}


@pytest.mark.parametrize(("part", "kind"), [("/movements", "movements"), ("/suppliers", "supplier_costs")])
def test_the_check_reports_a_lost_list_as_a_difference(make_reader, engine, part, kind):
    reader, _ = make_reader()
    answer(reader, part, body(without_data))
    assert run_check(reader, engine) == 1
    with engine.connect() as c:
        row = c.execute(select(contract_checks).where(contract_checks.c.kind == kind)).one()
    assert row.result == "differs" and row.findings == [{"field": "data", "problem": "missing", "expected": "list", "found": "absent"}]


# --- T090: a changed field inside the stock levels -------------------------------------------------------------------------

def renamed(b):
    levels = [{("qty" if k == "on_hand" else k): v for k, v in lv.items()} for lv in b["data"]["stock_levels"]]
    return {**b, "data": {**b["data"], "stock_levels": levels}}


def detail(i, levels):
    return {"id": i, "product_id": i, "stock_levels": levels}


def test_a_changed_level_field_is_drift_even_when_other_variants_have_no_levels():
    pages = [[detail(i, [] if i % 2 else [{"warehouse_id": 1, "qty": 3}])] for i in range(60)]
    assert judge("lots", pages).drift == ["stock_levels.missing:on_hand"]
    some = [[detail(i, [{"warehouse_id": 1, **({"qty": 3} if i == 5 else {"on_hand": 3})}])] for i in range(60)]
    assert judge("lots", some).drift == [] and judge("lots", some).bad == [5]


def test_the_check_finds_a_changed_level_field_after_a_variant_without_levels(make_reader, engine):
    reader, _ = make_reader()
    calls = []

    def fn(res):
        if res.request.url.path.rsplit("/", 1)[-1].isdigit():
            calls.append(1)
            b = res.json()
            b = {**b, "data": {**b["data"], "stock_levels": []}} if len(calls) == 1 else renamed(b)
            return httpx.Response(200, json=b, request=res.request)
        return res
    answer(reader, "", fn)
    assert run_check(reader, engine) == 1
    with engine.connect() as c:
        row = c.execute(select(contract_checks).where(contract_checks.c.kind == "lots")).one()
    assert row.findings == [{"field": "stock_levels.on_hand", "problem": "missing", "expected": "number", "found": "absent"}]


# --- T091: a list row without a usable identifier --------------------------------------------------------------------------

@pytest.mark.parametrize(("kind", "part", "entity"), [("lots", "/variants", "variant"), ("supplier_costs", "/products", "product")])
def test_a_list_row_without_identifier_goes_to_review_and_the_rest_continue(make_reader, engine, store, kind, part, entity):
    reader, _ = make_reader()
    answer(reader, part, body(lambda b: {**b, "data": [{**b["data"][0], "id": None}, *b["data"][1:]]}))
    res = PerItemSync(reader, engine, store, kind).run()
    assert res.status == "committed" and res.fetched > 0
    assert {"kind": kind, "entity": entity, "external_id": "-", "code": "malformed_record"} in res.issues


def test_a_list_without_any_identifier_is_drift(make_reader, engine, store):
    reader, _ = make_reader()
    answer(reader, "/variants", body(lambda b: {**b, "data": [{k: v for k, v in r.items() if k != "id"} for r in b["data"]]}))
    assert PerItemSync(reader, engine, store, "lots").run().reason == "contract_drift"


# --- T092: an error in the middle of a run ---------------------------------------------------------------------------------

def unreachable(_res):
    raise httpx.ReadTimeout("synthetic")


@pytest.mark.parametrize(("fail", "reason"), [(lambda res: httpx.Response(400, request=res.request), "error"), (unreachable, "error"),
                                              (lambda res: httpx.Response(401, request=res.request), "token_rejected")])
def test_items_read_before_an_error_are_kept_and_not_asked_for_again(make_reader, engine, store, fail, reason):
    reader, app = make_reader()
    ids = sorted(v["id"] for v in app.state.mock.data.variants)
    answer(reader, f"/variants/{ids[7]}", fail)
    res = PerItemSync(reader, engine, store, "lots").run()
    assert (res.status, res.reason, res.fetched) == ("failed", reason, 7)
    [doc] = docs(engine, store)
    assert [d["variant_id"] for d in doc["variant_details"]] == ids[:7] and cursor(engine, "lots")["after_id"] == ids[6]
    again, _ = make_reader()
    nxt = PerItemSync(again, engine, store, "lots").run()
    asked = [e["path"] for e in again.log]
    assert nxt.status == "committed" and nxt.reconciled and len(asked) == len(ids) - 7      # neither the list nor the seven details again


def test_an_error_during_movements_leaves_no_run_open(make_reader, engine, store):
    reader, _ = make_reader()
    answer(reader, "/movements", unreachable)
    with pytest.raises(SiwebError):
        MovementSync(reader, engine, store).run()
    assert runs(engine) == ["failed"] and cursor(engine, "movements") is None


# --- T095: the check without a usable answer -------------------------------------------------------------------------------

@pytest.mark.parametrize("fail", [unreachable, lambda res: httpx.Response(200, text="<html>", request=res.request)])
def test_the_check_ends_incomplete_and_keeps_what_it_read(make_reader, engine, caplog, fail):
    reader, _ = make_reader()
    answer(reader, "/variants", fail)
    assert run_check(reader, engine) == 3
    assert "CHECK_INCOMPLETE reason=erp_error" in caplog.text
    with engine.connect() as c:
        assert {r.kind: r.result for r in c.execute(select(contract_checks)).all()} == {"warehouses": "match", "products": "match"}


# --- T096: movement counts -------------------------------------------------------------------------------------------------

def test_after_drift_nothing_is_reported_as_stored(make_reader, engine, store):
    reader, _ = make_reader()
    pages = []

    def second_page_changed(b):
        pages.append(1)
        return b if len(pages) == 1 else {**b, "data": [{**r, "quantity": str(r["quantity"])} for r in b["data"]]}
    answer(reader, "/movements", body(second_page_changed))
    res = MovementSync(reader, engine, store).run()
    assert res.reason == "contract_drift" and (res.fetched, res.stored, res.errors, res.known) == (0, 0, 0, 0)


def test_a_movement_without_identifier_counts_as_received_and_in_review(make_reader, engine, store):
    reader, _ = make_reader()
    pages = []

    def first_row_without_id(b):
        pages.append(1)
        return b if len(pages) > 1 else {**b, "data": [{k: v for k, v in b["data"][0].items() if k != "id"}, *b["data"][1:]]}
    answer(reader, "/movements", body(first_row_without_id))
    res = MovementSync(reader, engine, store).run()
    assert res.fetched == res.stored + res.known + res.errors == res.siweb_total and res.reconciled

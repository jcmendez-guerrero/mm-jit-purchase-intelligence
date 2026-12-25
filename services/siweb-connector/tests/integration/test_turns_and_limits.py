"""Feature 022, phase 11 (T109 to T112, T116): turns of the per-item kinds, values the services cannot store, an unreadable newest
timestamp, stopping at the first changed block, and counts in one unit. Synthetic data only."""

from datetime import UTC, datetime, timedelta

import httpx
import job
import pytest
from contract.shapes import BLOCK, MAX_TEXT, Judge, judge, problems
from db.tables import sync_checkpoints, sync_runs
from sqlalchemy import insert, select
from sync.per_item import PerItemSync
from sync.runner import MovementSync
from sync.snapshot import SnapshotSync
from test_defective_answers import answer, body, docs
from test_review_and_cycle import LINK, MOVEMENT, NOW, VARIANT, first_row, states

GOOD = {
    "warehouses": {"id": 1, "name": "Almacén"}, "products": {"id": 1, "name": "Producto", "product_type": "product"}, "variants": VARIANT,
    "lots": {"id": 1, "product_id": 1, "stock_levels": []}, "stock_levels": {"warehouse_id": 1, "on_hand": 1}, "supplier_costs": LINK, "movements": MOVEMENT}


# --- T109 ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("open_cycles", "lots_h", "suppliers_h", "expected"), [
    ((), None, None, False),                              # the first load follows FR-019
    ((), 2, 1, False), ((), 1, 2, True), ((), 1, None, True),
    (("supplier_costs",), 1, 2, True), (("lots",), 1, 2, False), (("lots", "supplier_costs"), 1, 2, False)])
def test_whose_turn_it_is(engine, open_cycles, lots_h, suppliers_h, expected):
    with engine.begin() as c:
        for kind in open_cycles:
            c.execute(insert(sync_checkpoints).values(kind=kind, backfill_cursor={"after_id": 0}))
        for kind, hours in (("lots", lots_h), ("supplier_costs", suppliers_h)):
            if hours is not None:
                at = NOW - timedelta(hours=hours)
                c.execute(insert(sync_runs).values(id=kind, kind=kind, status="committed", started_at=at, finished_at=at))
    assert job.suppliers_first(engine) is expected


# --- T110 ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("kind", "field", "size"), [(k, f, n) for k, sizes in MAX_TEXT.items() for f, n in sizes.items()])
def test_a_text_longer_than_its_column_is_a_bad_record_and_never_drift(kind, field, size):
    assert problems(kind, {**GOOD[kind], field: "x" * size}) == []
    assert problems(kind, {**GOOD[kind], field: "x" * (size + 1)}) == [f"size:{field}"]
    verdict = judge(kind, [[{**GOOD[kind], field: "x" * (size + 1)}] * BLOCK])
    assert verdict.drift == [] and len(verdict.bad) == BLOCK


@pytest.mark.parametrize(("kind", "change"), [
    ("products", {"brand": "a\0b"}), ("products", {"name": "\ud800"}), ("variants", {"total_on_hand": 2**31}), ("movements", {"id": 2**63}),
    ("movements", {"unit_cost_cents": 10**12}), ("lots", {"price_tax_rate": -1}), ("lots", {"cost_tax_rate": "1000"})])
def test_a_value_the_database_refuses_is_a_bad_record(kind, change):
    assert problems(kind, {**GOOD[kind], **change}) == [f"size:{next(iter(change))}"]
    assert problems("movements", {**MOVEMENT, "id": 2**40}) == []


def test_a_number_that_is_not_finite_has_the_wrong_type():
    assert problems("movements", {**MOVEMENT, "unit_cost_cents": float("nan")}) == ["type:unit_cost_cents"]


def test_one_long_reference_goes_to_review_and_the_other_movements_are_announced(make_reader, engine, store):
    reader, _ = make_reader()
    answer(reader, "/movements", first_row({"reference_id": "9" * 61}))
    res = MovementSync(reader, engine, store, clock=lambda: NOW).run()
    [doc] = docs(engine, store)
    [found] = res.issues
    assert res.status == "committed" and found["code"] == "malformed_record"
    assert len(doc["records"]) == res.fetched - 1 and int(found["external_id"]) not in {r["id"] for r in doc["records"]}


# --- T111 ------------------------------------------------------------------------------------------------------------------

def test_an_unreadable_newest_timestamp_loses_no_other_movement(make_reader, engine, store):
    reader, _ = make_reader()
    answer(reader, "/movements", first_row({"created_at": "2026-13-45 10:00:00"}))
    res = MovementSync(reader, engine, store, clock=lambda: NOW).run()
    [doc] = docs(engine, store)
    with engine.connect() as c:
        cp = c.execute(select(sync_checkpoints).where(sync_checkpoints.c.kind == "movements")).one()
    assert res.status == "committed" and res.stored > 0
    assert cp.last_movement_id == max(r["id"] for r in doc["records"]) and cp.last_created_at is not None


def test_the_date_comes_from_the_newest_readable_movement_also_over_several_nights():
    rows = [{"id": 9, "created_at": "nada"}, {"id": 8, "created_at": "2026-12-02T10:00:00Z"}, {"id": 7, "created_at": "2026-12-01T10:00:00Z"}]
    first = MovementSync._newest(None, rows[:1])
    assert (first["max_id"], first["max_created_at"]) == (9, None)
    last = MovementSync._newest(first, rows[1:])
    assert (last["max_id"], last["max_created_at"]) == (9, "2026-12-02T10:00:00Z")


# --- T112 ------------------------------------------------------------------------------------------------------------------

def without(name):
    def fn(b):
        rows = b["data"] if isinstance(b["data"], list) else [b["data"]]
        rows = [{k: v for k, v in r.items() if k != name} for r in rows]
        return {**b, "data": rows if isinstance(b["data"], list) else rows[0]}
    return fn


def test_a_changed_detail_stops_after_one_block(make_reader, engine, store):
    reader, app = make_reader()
    change = body(without("stock_levels"))
    answer(reader, "", lambda res: change(res) if res.request.url.path.rsplit("/", 1)[-1].isdigit() else res)
    res = PerItemSync(reader, engine, store, "lots").run()
    assert res.reason == "contract_drift" and len(app.state.mock.data.variants) > 5 * BLOCK
    assert res.requests_used <= BLOCK + -(-len(app.state.mock.data.variants) // 200)


@pytest.mark.parametrize("kind", ["movements", "variants"])
def test_a_changed_list_stops_at_its_first_page(make_reader, engine, store, kind):
    reader, _ = make_reader()
    answer(reader, f"/{kind}", body(without("variant_id" if kind == "movements" else "product_id")))
    sync = MovementSync(reader, engine, store, clock=lambda: NOW) if kind == "movements" else SnapshotSync(reader, engine, store, kind)
    res = sync.run()
    assert (res.status, res.reason, res.requests_used) == ("failed", "contract_drift", 1) and docs(engine, store) == []


def test_levels_of_details_with_few_lots_are_joined_until_a_block():
    j = Judge("lots")
    detail = {"id": 1, "product_id": 1, "stock_levels": []}
    seen = [j.add([{**detail, "stock_levels": [{"warehouse_id": 1, "qty": 3}]} if i % 2 else detail]) for i in range(60)]
    assert seen.index(True) == 2 * BLOCK - 1


# --- T116 ------------------------------------------------------------------------------------------------------------------

def test_supplier_lists_are_counted_by_product(make_reader, engine, store):
    reader, app = make_reader()
    pids = sorted(p["id"] for p in app.state.mock.data.products if p["status"] == "active")
    answer(reader, f"/products/{pids[0]}/suppliers", body(lambda b: {**b, "data": []}))
    answer(reader, f"/products/{pids[1]}/suppliers", body(lambda b: {**b, "data": [{**LINK, "contact_id": n, "supplier_name": None} for n in (1, 2)]}))
    res = PerItemSync(reader, engine, store, "supplier_costs").run()
    state = states(engine)["supplier_costs"]
    assert len(res.issues) == 2 and (state["stored"], state["known"], state["in_review"]) == (len(pids) - 1, 0, 1)
    assert res.fetched == state["processed"] == state["expected"] == len(pids)


def test_stock_details_are_counted_by_variant(make_reader, engine, store):
    reader, app = make_reader()
    app.state.mock.config.detail_overrides = {2: {"stock_levels": [{"warehouse_id": 1, "on_hand": None}]}, 3: None}
    PerItemSync(reader, engine, store, "lots").run()
    state = states(engine)["lots"]
    assert (state["stored"], state["known"], state["in_review"]) == (len(app.state.mock.data.variants) - 2, 0, 2)


def test_an_erp_error_in_a_list_leaves_its_own_run(make_reader, engine, store):
    reader, _ = make_reader(max_retries=0)
    SnapshotSync(reader, engine, store, "products", clock=lambda: datetime(2026, 12, 30, tzinfo=UTC)).run()
    answer(reader, "/products", lambda res: httpx.Response(500, request=res.request))
    res = SnapshotSync(reader, engine, store, "products", clock=lambda: NOW).run()
    state = states(engine)["products"]
    assert (res.status, res.reason) == ("failed", "error") and len(docs(engine, store)) == 1
    assert (state["state"], state["stored"], state["processed"]) == ("failed", 0, 0) and state["last_success_at"] is not None

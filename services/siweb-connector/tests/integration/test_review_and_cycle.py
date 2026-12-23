"""Feature 022, phase 10 (T100, T102, T103, T106): fractions go to review, rows in review are announced by identifier,
rejected movements are listed, and a finished kind reports its whole cycle. Synthetic data only."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jsonschema
import pytest
from contract.shapes import judge
from mapping.normalise import normalise_movement
from outbox.publisher import kind_states
from sync.per_item import PerItemSync
from sync.runner import MovementSync
from sync.snapshot import SnapshotSync
from test_defective_answers import answer, body, docs

EVENTS = Path(__file__).resolve().parents[4] / "packages/contracts/events"
ISSUE = json.loads((EVENTS / "siweb.sync.status.v1.schema.json").read_text())["$defs"]["payload"]["properties"]["issues"]["items"]
COMPLETED = json.loads((EVENTS / "siweb.sync.completed.v1.schema.json").read_text())["$defs"]["payload"]
NOW = datetime(2026, 12, 31, 3, 0, tzinfo=UTC)

VARIANT = {"id": 1, "product_id": 1, "sku": "SYN-1", "total_on_hand": 2, "is_infinite_stock": False}
MOVEMENT = {"id": 1, "created_at": "2026-12-01T10:00:00Z", "variant_id": 1, "quantity": -1, "reason": "sale_shipment"}
LINK = {"contact_id": 1, "supplier_name": "Proveedor sintético", "purchase_cost_cents": 100}


def first_row(change):
    """Change only the first row of the first page."""
    pages = []

    def fn(b):
        pages.append(1)
        return b if len(pages) > 1 else {**b, "data": [{**b["data"][0], **change}, *b["data"][1:]]}
    return body(fn)


def states(engine):
    with engine.begin() as c:
        return {k["kind"]: k for k in kind_states(c, {})}


# --- T100 ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("kind", "row", "field"), [
    ("movements", MOVEMENT, "quantity"),
    *[("variants", VARIANT, f) for f in ("total_on_hand", "total_reserved", "total_allocated", "total_available", "reorder_point")],
    *[("supplier_costs", LINK, f) for f in ("lead_time_days", "min_order_qty")]])
def test_a_fraction_is_a_bad_record_and_a_whole_number_sent_as_decimal_is_not(kind, row, field):
    good = [{**row, "id": i} for i in range(20)]
    assert judge(kind, [[*good, {**row, field: 2.5}]]).bad == [20]
    assert judge(kind, [[*good, {**row, field: 2.0}]]).bad == []


def test_a_fractional_movement_is_never_truncated(make_reader, engine, store):
    reader, _ = make_reader()
    answer(reader, "/movements", first_row({"quantity": -1.5}))
    res = MovementSync(reader, engine, store, clock=lambda: NOW).run()
    [doc] = docs(engine, store)
    [found] = res.issues
    assert found["code"] == "malformed_record" and int(found["external_id"]) not in {r["id"] for r in doc["records"]}
    with pytest.raises(ValueError):
        normalise_movement({**MOVEMENT, "quantity": -1.5})


# --- T102 ------------------------------------------------------------------------------------------------------------------

def test_a_list_announces_the_identifiers_in_review_and_the_rows_without_one(make_reader, engine, store):
    reader, app = make_reader()
    ids = [p["id"] for p in app.state.mock.data.products]
    answer(reader, "/products", body(lambda b: {**b, "data": [
        {**r, "name": None} if r["id"] == ids[0] else ({**r, "id": None} if r["id"] == ids[1] else r) for r in b["data"]]}))
    res = SnapshotSync(reader, engine, store, "products").run()
    [doc] = docs(engine, store)
    jsonschema.validate(doc, COMPLETED)
    assert res.reconciled and doc["ids_in_review"] == [ids[0]] and doc["rows_without_id"] == 1


# --- T103 ------------------------------------------------------------------------------------------------------------------

def test_a_movement_rejected_for_its_shape_is_an_issue_by_code_and_identifiers_only(make_reader, engine, store):
    reader, _ = make_reader()
    answer(reader, "/movements", first_row({"reason": None}))
    res = MovementSync(reader, engine, store, clock=lambda: NOW).run()
    [found] = res.issues
    jsonschema.validate(found, ISSUE)
    assert (found["kind"], found["entity"], found["code"]) == ("movements", "movement", "malformed_record")
    assert set(found) == {"kind", "entity", "external_id", "variant_id", "code"} and found["external_id"].isdigit()


def test_movements_of_a_changed_answer_are_not_listed_one_by_one(make_reader, engine, store):
    reader, _ = make_reader()
    answer(reader, "/movements", body(lambda b: {**b, "data": [{**r, "reason": None} for r in b["data"]]}))
    res = MovementSync(reader, engine, store, clock=lambda: NOW).run()
    assert res.reason == "contract_drift" and res.issues == []


# --- T106 ------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["lots", "movements"])
def test_a_finished_kind_reports_the_whole_cycle_and_its_start(make_reader, engine, store, kind):
    at = [NOW]
    runs = 0
    while runs < 40:
        reader, _ = make_reader(per_hour=60 if kind == "lots" else 8)
        sync = PerItemSync(reader, engine, store, "lots", clock=lambda: at[0]) if kind == "lots" else MovementSync(reader, engine, store, clock=lambda: at[0])
        res = sync.run()
        runs += 1
        assert states(engine)[kind]["cycle_started_at"] == NOW.isoformat()      # an issue of the first run is not closed by the last one
        if res.status == "committed":
            break
        at[0] += timedelta(hours=1)
    state = states(engine)[kind]
    assert runs > 1 and state["state"] == "committed" and state["processed"] == state["expected"] == res.siweb_total


def test_a_list_read_whole_reports_its_own_run(make_reader, engine, store):
    reader, _ = make_reader()
    res = SnapshotSync(reader, engine, store, "products").run()
    assert states(engine)["products"]["processed"] == res.fetched == res.siweb_total

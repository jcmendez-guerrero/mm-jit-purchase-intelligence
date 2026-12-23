"""Feature 022 (T068, research R10): `python -m job check` compares the ERP's answers with the shapes table. Synthetic mock only."""

import json
import logging
from datetime import UTC, datetime, timedelta

import pytest
from contract.check import LIMIT, accept, run_check
from contract.shapes import REQUIRED, SHAPES_VERSION
from db.tables import contract_checks
from httpx import Response
from siweb_mock.state import MockConfig
from sqlalchemy import insert, select

NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)          # any hour: the check is not limited to the night window


def results(engine):
    with engine.connect() as c:
        return {r.kind: r for r in c.execute(select(contract_checks)).all()}


def change(reader, part, fn):
    original = reader.http.get

    def get(url, **kw):
        answer = original(url, **kw)
        if part in str(url).split("?")[0]:
            return Response(answer.status_code, json=fn(answer.json()), request=answer.request)
        return answer
    reader.http.get = get


def test_an_unchanged_erp_matches_every_kind_within_44_requests(make_reader, engine, caplog):
    reader, _ = make_reader()
    with caplog.at_level(logging.INFO):
        assert run_check(reader, engine, clock=lambda: NOW) == 0
    found = results(engine)
    assert {k: r.result for k, r in found.items()} == {k: "match" for k in ("warehouses", "products", "variants", "movements", "lots", "supplier_costs")}
    assert all(r.shapes_version == SHAPES_VERSION for r in found.values()) and reader.requests_made <= LIMIT
    assert caplog.text.count("CHECK_OK") == 6
    assert "CHECK_TOTALS variants=" in caplog.text and "variants=None" not in caplog.text


def test_a_removed_and_a_changed_field_are_both_named_without_any_value(make_reader, engine, caplog):
    reader, app = make_reader()
    change(reader, "/warehouses", lambda b: {**b, "data": [{k: v for k, v in r.items() if k != "name"} for r in b["data"]]})
    change(reader, "/movements", lambda b: {**b, "data": [{**r, "quantity": str(r["quantity"])} for r in b["data"]]})
    with caplog.at_level(logging.INFO):
        assert run_check(reader, engine, clock=lambda: NOW) == 1
    found = results(engine)
    assert found["warehouses"].result == "differs" and found["movements"].result == "differs" and found["products"].result == "match"
    assert {"field": "name", "problem": "missing", "expected": "str", "found": "absent"} in found["warehouses"].findings
    assert {"field": "quantity", "problem": "type", "expected": "number", "found": "str"} in found["movements"].findings
    assert "CHECK_DIFFERS kind=warehouses field=name" in caplog.text and "CHECK_DIFFERS kind=movements field=quantity" in caplog.text
    text = caplog.text + json.dumps([r.findings for r in found.values()])
    names = [w["name"] for w in app.state.mock.data.warehouses] + [p["name"] for p in app.state.mock.data.products[:50]]
    assert not [n for n in names if n and n in text]                        # no value of the simulated data


def test_a_kind_without_an_example_is_not_verifiable_and_only_that_can_be_accepted(make_reader, engine):
    reader, app = make_reader()
    variants = app.state.mock.data.variants
    app.state.mock.config.detail_overrides.update({v["id"]: {"stock_levels": []} for v in variants})
    assert run_check(reader, engine, clock=lambda: NOW) == 3
    assert results(engine)["lots"].result == "not_verifiable" and reader.requests_made <= LIMIT
    assert accept(engine, "warehouses", now=NOW) == 1                       # a match is not accepted
    assert accept(engine, "lots", now=NOW) == 0 and results(engine)["lots"].result == "accepted"


def test_without_enough_allowance_nothing_is_sent_and_earlier_results_stay(make_reader, engine, caplog):
    reader, _ = make_reader(per_hour=LIMIT - 1)
    with engine.begin() as c:
        c.execute(insert(contract_checks).values(kind="warehouses", shapes_version=SHAPES_VERSION, result="match", findings=[], checked_at=NOW))
    assert run_check(reader, engine, clock=lambda: NOW) == 4
    assert reader.requests_made == 0 and "CHECK_NOT_RUN reason=budget" in caplog.text and results(engine)["warehouses"].result == "match"


def test_slow_answers_end_the_check_in_under_five_minutes_and_unreached_kinds_keep_their_result(make_reader, engine):
    reader, _ = make_reader()
    clock = {"t": NOW}
    original = reader.http.get

    def slow(url, **kw):
        clock["t"] += timedelta(seconds=40)
        return original(url, **kw)
    reader.http.get = slow
    with engine.begin() as c:
        c.execute(insert(contract_checks).values(kind="supplier_costs", shapes_version=SHAPES_VERSION, result="accepted", findings=[], checked_at=NOW))
    run_check(reader, engine, clock=lambda: clock["t"])
    assert clock["t"] - NOW < timedelta(minutes=5)
    assert results(engine)["supplier_costs"].result == "accepted"


def test_rejected_access_is_exit_1(make_reader, engine):
    other = MockConfig()
    other.token = "another-" + other.token          # the mock expects a different token: access is rejected
    reader, _ = make_reader(config=other)
    assert run_check(reader, engine, clock=lambda: NOW) == 1


CASES = [(k, f) for k in ("warehouses", "products", "variants", "movements") for f in REQUIRED[k]] + \
        [("supplier_costs", f) for f in REQUIRED["supplier_costs"]] + [("lots", f) for f in REQUIRED["lots"]] + \
        [("lots", f"stock_levels.{f}") for f in REQUIRED["stock_levels"]]
PATH_PART = {"warehouses": "/warehouses", "products": "/products", "variants": "/variants", "movements": "/movements",
             "supplier_costs": "/suppliers"}


def drop(field):
    def row(r):
        if "." in field:
            head, sub = field.split(".")
            return {**r, head: [{k: v for k, v in lv.items() if k != sub} for lv in r.get(head) or []]}
        return {k: v for k, v in r.items() if k != field}
    return lambda body: {**body, "data": row(body["data"]) if isinstance(body["data"], dict) else [row(r) for r in body["data"]]}


@pytest.mark.parametrize(("kind", "field"), CASES)
def test_every_required_field_removed_in_turn_is_found(make_reader, engine, kind, field):
    reader, _ = make_reader()
    if kind == "lots":                                            # only the detail answer, not the variants list
        original = reader.http.get

        def get(url, **kw):
            answer = original(url, **kw)
            path = str(url).split("?")[0]
            if path.rsplit("/", 1)[-1].isdigit() and "/variants/" in path:
                return Response(answer.status_code, json=drop(field)(answer.json()), request=answer.request)
            return answer
        reader.http.get = get
    else:
        change(reader, PATH_PART[kind], drop(field))
    assert run_check(reader, engine, clock=lambda: NOW) == 1
    found = results(engine)[kind]
    assert found.result == "differs" and {"field": field, "problem": "missing"}.items() <= found.findings[0].items()
    assert all(set(f) == {"field", "problem", "expected", "found"} for f in found.findings)


def test_an_erp_error_is_not_retried_and_ends_the_check_as_not_verified(make_reader, engine):
    reader, _ = make_reader(config=MockConfig(missing_pages={1}))       # the first movements page answers 500 once
    assert run_check(reader, engine, clock=lambda: NOW) == 3
    found = results(engine)
    assert {k: r.result for k, r in found.items()} == {"warehouses": "match", "products": "match", "variants": "match"}
    assert reader.requests_made == 4 and reader.retries == 0

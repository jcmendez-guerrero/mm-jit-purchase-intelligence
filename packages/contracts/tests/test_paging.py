"""T044 (feature 023): one set of search, order and page rules for every list."""

import json
import random
from decimal import Decimal
from pathlib import Path

import jsonschema
import pytest
from fastapi import HTTPException
from mmi_common.paging import UNLIMITED, PageQuery, checked, fold, paginate

ROWS = [
    {"id": 1, "sku": "SYN-3", "name": "Champú árbol", "cost": Decimal("9.90"), "stock": 5},
    {"id": 2, "sku": "SYN-1", "name": "Pienso", "cost": Decimal("10.00"), "stock": None},
    {"id": 3, "sku": "SYN-2", "name": "Árnica", "cost": None, "stock": UNLIMITED},
    {"id": 4, "sku": "SYN-4", "name": "Correa", "cost": Decimal("9.90"), "stock": 12},
]
SORTS = {"sku": lambda r: r["sku"], "name": lambda r: r["name"], "cost": lambda r: r["cost"], "stock": lambda r: r["stock"]}


def run(rows=ROWS, keep=None, **kw):
    got, info = paginate(rows, PageQuery(**kw), key=lambda r: r["id"], sku=lambda r: r["sku"], search=lambda r: (r["sku"], r["name"]), sorts=SORTS, keep=keep)
    schema = json.loads((Path(__file__).resolve().parents[1] / "dto" / "page_info.v1.schema.json").read_text())
    jsonschema.validate(info, schema)
    return [r["id"] for r in got], info


def test_search_ignores_case_and_accents_in_sku_and_name():
    assert run(q="ARBOL")[0] == [1]
    assert run(q="arnica")[0] == [3]
    assert run(q="syn-")[1]["total"] == 4
    assert run(q="nada")[1]["total"] == 0 and run(q="nada")[1]["total_all"] == 4


def test_no_value_then_unlimited_go_last_in_both_directions():
    assert run(sort="stock", order="asc")[0] == [1, 4, 2, 3]
    assert run(sort="stock", order="desc")[0] == [4, 1, 2, 3]


def test_amounts_are_compared_as_decimals_and_ties_follow_the_sku():
    assert run(sort="cost", order="asc")[0] == [1, 4, 2, 3]          # 9.90 before 10.00, not text order
    assert run(sort="cost", order="desc")[0] == [2, 1, 4, 3]         # the tie stays SYN-3, SYN-4


def test_names_sort_without_accents():
    assert run(sort="name", order="asc")[0] == [3, 1, 4, 2]


def test_an_unknown_sort_is_refused():
    with pytest.raises(HTTPException) as e:
        run(sort="secret", order="asc")
    assert e.value.status_code == 422 and e.value.detail == "request_invalid"


@pytest.mark.parametrize("bad", [{"order": "asc"}, {"sort": "sku", "order": "up"}, {"page": 0}, {"page_size": 7}, {"q": "a"}, {"q": "x" * 61}, {"q": " a "}, {"q": "a\x00b"}])
def test_a_bad_query_is_refused(bad):
    args = {"q": None, "sort": None, "order": None, "page": 1, "page_size": 50, "version": None, **bad}
    with pytest.raises(HTTPException):
        checked(**args)


def test_a_page_past_the_end_gives_the_last_one_and_an_empty_list_gives_page_one():
    rows = [{"id": i, "sku": f"S{i:03}", "name": "n", "cost": None, "stock": None} for i in range(60)]
    ids, info = run(rows, page=99, page_size=25)
    assert ids == list(range(50, 60)) and info["page"] == 3
    assert run([], page=4)[1]["page"] == 1


def test_filters_change_the_total_but_not_the_whole():
    _ids, info = run(keep=lambda r: r["cost"] is not None)
    assert (info["total"], info["total_all"]) == (3, 4)


def test_a_changed_list_is_reported_and_an_unchanged_one_is_not():
    v = run()[1]["version"]
    assert run(version=v)[1]["changed"] is False
    assert run(ROWS[1:], version=v)[1]["changed"] is True
    assert run()[1]["changed"] is False


def test_pages_cover_every_record_once_in_the_order_of_an_independent_sort():
    rnd = random.Random(23)  # noqa: S311 - synthetic test data
    rows = [{"id": i, "sku": f"S{rnd.randrange(400):03}", "name": "n", "cost": rnd.choice([None, Decimal(rnd.randrange(50))]), "stock": None} for i in range(700)]
    want = [r["id"] for r in sorted(rows, key=lambda r: (r["cost"] is None, -(r["cost"] or 0), fold(r["sku"]), r["id"]))]
    got = [i for p in range(1, 8) for i in run(rows, sort="cost", order="desc", page=p, page_size=100)[0]]
    assert got == want

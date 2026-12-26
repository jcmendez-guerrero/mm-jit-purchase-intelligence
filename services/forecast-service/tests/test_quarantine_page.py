"""Feature 023 (T047): every quarantined row can be reached page by page and the counts match, whatever the order or the filter."""

import json
from collections import Counter
from pathlib import Path

import jsonschema
import pytest
from db.tables import seed_datasets, seed_quarantine
from i18n import t
from sqlalchemy import insert
from test_imports_api import api, h, sf, up  # noqa: F401 - api is a fixture

REASONS = ("import_unknown_sku", "import_invalid_date", "import_negative_quantity")
PAGE_INFO = json.loads((Path(__file__).resolve().parents[3] / "packages/contracts/dto/page_info.v1.schema.json").read_text(encoding="utf-8"))


@pytest.fixture
def dataset(api, engine):  # noqa: F811
    """A dataset with 330 quarantined rows; row 7 has two problems."""
    did = up(api, sf.static("valid.csv")).json()["id"]
    rows = [{"dataset_id": did, "row_no": n, "reason_key": REASONS[n % 3], "reason_params": {"sku": f"EJ-{n:04d}"}} for n in range(2, 331)]
    rows.append({"dataset_id": did, "row_no": 7, "reason_key": "import_unknown_sku", "reason_params": None})
    with engine.begin() as c:
        c.execute(insert(seed_quarantine), rows)
        assert c.execute(seed_datasets.select().where(seed_datasets.c.id == did)).first()
    return did, rows


def get(api, did, **params):  # noqa: F811
    return api.get(f"/imports/{did}/quarantine", params=params, headers=h("viewer"))


@pytest.mark.parametrize("size", [25, 50, 100, 200])
@pytest.mark.parametrize("order", [{}, {"sort": "row", "order": "desc"}, {"sort": "reason"}])
def test_every_row_is_on_exactly_one_page(api, dataset, size, order):  # noqa: F811
    did, rows = dataset
    first = get(api, did, page=1, page_size=size, **order).json()
    jsonschema.validate(first["page_info"], PAGE_INFO)
    pages = -(-len(rows) // size)
    seen = [r for p in range(1, pages + 1) for r in get(api, did, page=p, page_size=size, **order).json()["rows"]]
    assert first["page_info"]["total"] == first["page_info"]["total_all"] == len(seen) == len(rows)
    assert Counter((r["row_no"], r["reason_key"]) for r in seen) == Counter((r["row_no"], r["reason_key"]) for r in rows)
    if not order:
        assert [r["row_no"] for r in seen] == sorted(r["row_no"] for r in rows)
    elif order["sort"] == "row":
        assert [r["row_no"] for r in seen] == sorted((r["row_no"] for r in rows), reverse=True)
    else:
        texts = [t(f"reason.{r['reason_key']}") for r in seen]
        assert texts == sorted(texts, key=str.casefold)                                      # ordered as the person reads it


def test_the_filter_and_the_search_count_what_they_show(api, dataset):  # noqa: F811
    did, rows = dataset
    info = get(api, did, page=1, reason="import_invalid_date").json()
    expected = sum(r["reason_key"] == "import_invalid_date" for r in rows)
    assert info["page_info"]["total"] == expected and info["page_info"]["total_all"] == len(rows) and {r["reason_key"] for r in info["rows"]} == {"import_invalid_date"}
    assert [r["row_no"] for r in get(api, did, page=1, q="ej-0123").json()["rows"]] == [123]
    assert get(api, did, page=1, q="catalogo sincronizado").json()["page_info"]["total"] == sum(r["reason_key"] == "import_unknown_sku" for r in rows)


def test_a_page_past_the_end_is_the_last_one_and_a_change_is_said(api, dataset, engine):  # noqa: F811
    did, rows = dataset
    last = get(api, did, page=999).json()
    assert last["page_info"]["page"] == 7 and len(last["rows"]) == len(rows) - 300
    with engine.begin() as c:
        c.execute(insert(seed_quarantine).values(dataset_id=did, row_no=900, reason_key="import_invalid_date"))
    assert get(api, did, page=2, version=last["page_info"]["version"]).json()["page_info"]["changed"]


@pytest.mark.parametrize("bad", [{"sort": "sku"}, {"reason": "other"}, {"page_size": 10}, {"order": "asc"}, {"q": "a"}])
def test_an_unknown_value_is_refused(api, dataset, bad):  # noqa: F811
    res = get(api, dataset[0], page=1, **bad)
    assert res.status_code == 422 and res.json() == {"detail": "request_invalid"}


def test_without_page_and_in_a_file_every_row_comes_at_once(api, dataset):  # noqa: F811
    did, rows = dataset
    whole = get(api, did).json()
    assert set(whole) == {"rows"} and len(whole["rows"]) == len(rows)
    assert len(get(api, did, format="csv", page=1, page_size=25).text.strip().splitlines()) == len(rows) + 1
    assert get(api, "nope", page=1).status_code == 404

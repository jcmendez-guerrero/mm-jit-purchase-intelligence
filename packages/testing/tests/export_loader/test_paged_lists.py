"""Feature 023 (T059): the review and difference lists of the local loader, one page at a time. Synthetic rows; the same identities as the whole lists."""

from __future__ import annotations

from collections import Counter

import pytest
from test_loader_app import hdr, parts  # noqa: F401 - parts is a fixture

REVIEW = [{"row": n, "code": ("zero_cost", "missing_sku", "invalid_number")[n % 3], "detail": f"Fila sintética {n}", "source": "loader"} for n in range(2, 262)]
DIFFERENCES = [{"id": f"d-{n:03d}", "sku": f"SYN-{n * 7 % 211:06d}", "field": ("reorder_point", "pack_size")[n % 2], "app_value": "1", "file_value": "2", "status": "open"} for n in range(211)]

DECIDED = {**DIFFERENCES[0], "id": "d-decided", "status": "accepted"}


@pytest.fixture
def get(parts):  # noqa: F811
    client, issuer, _, _, svc = parts
    svc.store.save_last({**svc.store.last(), "runs": [{"kind": "inventory", "review": REVIEW}], "differences": [*DIFFERENCES, DECIDED]})
    return lambda path, **params: client.get(path, params=params, headers=hdr(issuer))


@pytest.mark.parametrize(("path", "ident", "total"), [("/review", lambda r: (r["row"], r["code"]), len(REVIEW)), ("/differences", lambda d: d["id"], len(DIFFERENCES))])
@pytest.mark.parametrize("order", [{}, {"sort": "sku"}, {"sort": "reason", "order": "desc"}])
def test_every_record_is_on_exactly_one_page_and_the_whole_list_stays(get, path, ident, total, order):
    whole = get(path).json()
    assert isinstance(whole, list) and len(whole) == total + (path == "/differences")
    whole = [r for r in whole if r.get("status", "open") == "open"]                                        # a decided difference is on no page
    pages = [get(path, page=p, page_size=50, **order).json() for p in range(1, -(-total // 50) + 1)]
    assert Counter(ident(i) for p in pages for i in p["items"]) == Counter(ident(i) for i in whole)
    assert all(p["page_info"]["total"] == p["page_info"]["total_all"] == total for p in pages) and len({p["page_info"]["version"] for p in pages}) == 1


def test_differences_are_ordered_filtered_and_searched(get):
    expected = sorted(DIFFERENCES, key=lambda d: d["sku"], reverse=True)
    assert [d["sku"] for d in get("/differences", page=1, page_size=200, sort="sku", order="desc").json()["items"]] == [d["sku"] for d in expected][:200]
    pack = get("/differences", page=1, reason="pack_size").json()
    assert pack["page_info"]["total"] == 105 and pack["page_info"]["total_all"] == 211 and {d["field"] for d in pack["items"]} == {"pack_size"}
    assert [d["sku"] for d in get("/differences", page=1, q="syn-000100").json()["items"]] == ["SYN-000100"]


def test_the_review_is_filtered_by_its_reason(get):
    got = get("/review", page=1, reason="missing_sku").json()
    assert got["page_info"]["total"] == sum(r["code"] == "missing_sku" for r in REVIEW) and {r["code"] for r in got["items"]} == {"missing_sku"}
    assert get("/review", page=1, q="sintetica 77").json()["items"][0]["row"] == 77


@pytest.mark.parametrize("bad", [{"sort": "row"}, {"page_size": 10}, {"order": "asc"}, {"q": "a"}])
def test_an_unknown_value_is_refused(get, bad):
    for path in ("/review", "/differences"):
        assert get(path, page=1, **bad).status_code == 422


def test_the_pages_need_the_same_identity(parts):  # noqa: F811
    client, *_ = parts
    assert client.get("/review?page=1").status_code == 401 and client.get("/differences?page=1").status_code == 401

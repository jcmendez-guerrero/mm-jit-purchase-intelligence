"""T070 (feature 023, SC-004): with 10,000 synthetic products every paged list answers a page, a search and a sort in under one second."""

import gc
import time

import pytest
from paged_support import client_for, seed, supplier_id
from proposal_support import h

BUDGET_S = 1.0
N = 10_000


@pytest.fixture(autouse=True)
def only_its_own_garbage():
    """Sets aside what earlier tests left in memory: one garbage collection over it (0.4 s, 0.8 s in CI) fell on whichever list was being timed."""
    gc.collect()
    gc.freeze()
    yield
    gc.unfreeze()


@pytest.mark.parametrize("n_suppliers", [1, 2000], ids=["one supplier with every product", "2,000 suppliers"])
def test_every_paged_list_answers_within_a_second(engine, n_suppliers):
    seed(engine, N, n_suppliers)
    client = client_for(engine)
    cases = {
        "/costs/page": ("cost", "champu"), "/cost-writes/page": ("value", "champu"), "/suppliers/page": ("name", "agora"), f"/suppliers/{supplier_id(1)}/links/page": ("cost", "champu"),
        "/suppliers/review-items/page": ("created", "producto"), "/proposals/prop/lines": ("risk", "champu"), "/scenarios/scen/lines": ("total", "champu"), "/special-orders": ("needed", "champu"),
    }
    took = {}
    for path, (sort, q) in cases.items():
        for params in ({"page": 1}, {"page": 3, "page_size": 200, "sort": sort, "order": "desc"}, {"page": 1, "q": q, "sort": sort}):
            start = time.perf_counter()
            r = client.get(path, params=params, headers=h("buyer"))
            took[path, params.get("q"), params.get("sort")] = time.perf_counter() - start
            assert r.status_code == 200, r.text
    print({k: round(v, 2) for k, v in took.items()})
    assert max(took.values()) < BUDGET_S, {k: round(v, 2) for k, v in took.items() if v >= BUDGET_S}

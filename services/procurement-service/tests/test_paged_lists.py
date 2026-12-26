"""T046 (feature 023, US4): paged lists of procurement. Expected orders and counts are worked out here from the unpaged answers, without the shared helper."""

import unicodedata
from datetime import datetime
from decimal import Decimal

import pytest
from db.tables import metadata, product_refs, suppliers
from paged_support import LOCAL, check, client_for, seed, supplier_id, uid, walk
from proposal_support import h
from sqlalchemy import event, insert, update

N = 130
D = Decimal
LISTS = {"/costs/page": "cost_page", "/cost-writes/page": "cost_write_page", "/suppliers/page": "supplier_page", f"/suppliers/{supplier_id(1)}/links/page": "supplier_link_page",
         "/suppliers/review-items/page": "supplier_review_page", "/proposals/prop/lines": "proposal_line_page", "/scenarios/scen/lines": "scenario_line_page"}


@pytest.fixture
def client(engine):
    seed(engine, N)
    return client_for(engine)


def get(client, path, role="viewer", **params):
    r = client.get(path, params=params, headers=h(role))
    assert r.status_code == 200, r.text
    return r.json()


def plain(text):
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def ordered(rows, value, sku, key, desc):
    """Values first in the requested direction, then the rows without one; ties by SKU, then by key, always ascending."""
    ties = lambda r: (plain(sku(r) or ""), key(r))  # noqa: E731
    known = sorted({value(r) for r in rows if value(r) is not None}, reverse=desc)
    return [r for v in known for r in sorted((x for x in rows if value(x) == v), key=ties)] + sorted((r for r in rows if value(r) is None), key=ties)


@pytest.mark.parametrize("path", LISTS)
def test_every_list_follows_its_schema_and_the_common_rules(client, path):
    body = check(LISTS[path], get(client, path, page_size=25))
    info = body["page_info"]
    assert (info["page"], info["page_size"], info["sort"], info["order"], info["changed"]) == (1, 25, None, None, False)
    assert info["total"] == info["total_all"] and len(body["items"]) == min(25, info["total"])
    last = get(client, path, page=999, page_size=25, version=info["version"])
    assert last["page_info"]["page"] == max(1, -(-info["total"] // 25)) and last["page_info"]["changed"] is False       # past the end: the last page
    assert get(client, path, version="other")["page_info"]["changed"] is True
    empty = check(LISTS[path], get(client, path, q="no existe nada"))
    assert empty["items"] == [] and empty["page_info"]["total"] == 0 and empty["page_info"]["total_all"] == info["total_all"]
    for bad in ({"sort": "secret"}, {"order": "asc"}, {"q": "a"}, {"page": 0}, {"page_size": 33}, {"sort": "name", "order": "up"}):
        assert client.get(path, params=bad, headers=h("viewer")).status_code == 422, bad
    for role in ("viewer", "buyer", "approver", "admin"):                             # the roles of the list it extends: every signed-in one
        assert client.get(path, headers=h(role)).status_code == 200


@pytest.mark.parametrize("path, params", [
    ("/costs/page", {"status": "x"}), ("/cost-writes/page", {"status": "succeeded"}), ("/suppliers/page", {"status": "x"}), ("/suppliers/page", {"classification": "x"}),
    (f"/suppliers/{supplier_id(1)}/links/page", {"source": "x"}), ("/suppliers/review-items/page", {"kind": "x"}), ("/suppliers/review-items/page", {"status": "x"}),
    ("/proposals/prop/lines", {"risk": "x"}), ("/proposals/prop/lines", {"modified": "x"}), ("/proposals/prop", {"lines": "all"}), ("/scenarios/scen", {"lines": "all"}),
])
def test_unknown_filter_values_are_refused(client, path, params):
    assert client.get(path, params=params, headers=h("viewer")).status_code == 422


@pytest.mark.parametrize("path", ["/suppliers/nope/links/page", "/proposals/nope/lines", "/scenarios/nope/lines"])
def test_an_unknown_parent_is_not_found(client, path):
    assert client.get(path, headers=h("viewer")).status_code == 404


def test_costs(client):
    old = get(client, "/costs")
    rows, info = walk(client, "/costs/page")
    assert len(old) == info["total"] == N and {r["status"] for r in old} == {"ok", "stale", "blocked_jump", "missing_cost"}
    extra = ("sku", "sku_missing", "product_name", "supplier_name")
    assert [{k: v for k, v in r.items() if k not in extra} for r in rows] == [{k: v for k, v in r.items() if k not in extra} for r in old]
    cost = lambda r: None if r["cost_with_recargo"] is None else D(r["cost_with_recargo"])  # noqa: E731
    key = lambda r: r["id"] or f"link:{r['product_id']}:{r['supplier_id']}"  # noqa: E731
    for sort, value in {"cost": cost, "sku": lambda r: r["sku"], "status": lambda r: r["status"], "name": lambda r: plain(r["product_name"]), "supplier": lambda r: plain(r["supplier_name"]),
                        "verified": lambda r: r["verified_at"] and datetime.fromisoformat(r["verified_at"])}.items():
        for order in ("asc", "desc"):
            got, _ = walk(client, "/costs/page", sort=sort, order=order)
            assert [key(r) for r in got] == [key(r) for r in ordered(rows, value, lambda r: r["sku"], key, order == "desc")], (sort, order)
    by_cost, _ = walk(client, "/costs/page", sort="cost", order="desc")
    n_missing = sum(r["cost_with_recargo"] is None for r in rows)
    assert n_missing > 0 and all(r["cost_with_recargo"] is None for r in by_cost[-n_missing:])
    assert [r["product_id"] for r in rows if r.get("sku_missing")] == [3]                     # flagged for review, never left out
    found, info = walk(client, "/costs/page", q="CHAMPU")                                      # case and accents do not matter
    assert {r["product_id"] for r in found} == {r["product_id"] for r in rows if "Champú" in r["product_name"]} and info["total_all"] == N
    one = next(r for r in rows if r["sku"])
    assert one["product_id"] in {r["product_id"] for r in get(client, "/costs/page", q=one["sku"][2:].lower())["items"]}
    got, info = walk(client, "/costs/page", supplier_id=supplier_id(2), status="ok")
    assert info["total"] == sum(r["supplier_id"] == supplier_id(2) and r["status"] == "ok" for r in rows) == len(got) > 0


def test_a_variant_cost_shows_its_own_variant(client, engine):
    with engine.begin() as c:
        c.execute(update(product_refs).where(product_refs.c.variant_id == 5).values(product_id=4))
        c.execute(insert(product_refs).values(variant_id=2_000, product_id=4, sku="SYN-OTRA", name="Otra variante"))
    row = next(r for r in walk(client, "/costs/page")[0] if r["product_id"] == 4)
    assert row["variant_id"] == 4 and row["product_name"].endswith(" 4")


def test_local_data_keeps_its_label_and_is_not_mixed(client, engine):
    """A product loaded from an export with the SKU of an ERP product stays a row of its own, with its own source and state."""
    with engine.begin() as c:
        c.execute(update(product_refs).where(product_refs.c.variant_id.in_((1, LOCAL + 10))).values(sku="SYN-IGUAL"))
    rows = {r["product_id"]: r for r in get(client, "/costs/page", q="syn-igual")["items"]}
    assert set(rows) == {1, LOCAL + 10} and rows[LOCAL + 10]["source"] == "inventory_export" and rows[1]["source"] == "siweb_product_supplier"
    assert all((r["source"] == "inventory_export") == (r["product_id"] >= LOCAL) for r in walk(client, "/costs/page")[0])
    writes = {r["product_id"]: r["status"] for r in get(client, "/cost-writes/page", q="syn-igual")["items"]}
    assert writes == {1: "pending_review", LOCAL + 10: "pending_link"}
    links = [r for i in range(1, 7) for r in walk(client, f"/suppliers/{supplier_id(i)}/links/page")[0]]
    assert len(links) == N and all((r["erp_link"] == "no_link") == (r["cost_source"] == "inventory_export") for r in links)


def test_cost_writes(client):
    old = get(client, "/cost-writes")
    rows, _ = walk(client, "/cost-writes/page")
    extra = ("sku", "product_name", "supplier_name", "created_at")
    assert [{k: v for k, v in r.items() if k not in extra} for r in rows] == old and len(old) == N
    assert not set(extra) & set(old[0])
    for sort, value in {"value": lambda r: D(r["proposed_value"]), "created": lambda r: datetime.fromisoformat(r["created_at"]), "supplier": lambda r: plain(r["supplier_name"]),
                        "sku": lambda r: r["sku"], "status": lambda r: r["status"]}.items():
        got, _ = walk(client, "/cost-writes/page", sort=sort, order="desc")
        assert [r["id"] for r in got] == [r["id"] for r in ordered(rows, value, lambda r: r["sku"], lambda r: r["id"], True)], sort
    assert walk(client, "/cost-writes/page", status="failed")[1]["total"] == sum(r["status"] == "failed" for r in old)


def test_suppliers(client, engine):
    with engine.begin() as c:
        c.execute(insert(suppliers).values(id="merged", name="Fusionado", merged_into=supplier_id(1)))
    old = get(client, "/suppliers")
    rows, info = walk(client, "/suppliers/page")
    assert rows == old and info["total_all"] == 6                                            # a merged supplier is in neither
    versions = {r["id"]: (r["version"], r["terms"] and r["terms"]["lead_time_days"]) for r in rows}
    assert versions[supplier_id(1)] == (4, 2) and versions[supplier_id(2)] == (0, None)       # the latest saved version, and the terms in force today
    got = get(client, "/suppliers/page", sort="name", order="desc")["items"]
    assert [r["name"] for r in got] == sorted((r["name"] for r in rows), key=plain, reverse=True)
    assert [r["id"] for r in get(client, "/suppliers/page", q="agora")["items"]] == [r["id"] for r in rows if "Ágora" in r["name"]] != []
    assert [r["id"] for r in get(client, "/suppliers/page", status="deactivated")["items"]] == [supplier_id(5)]
    assert {r["id"] for r in get(client, "/suppliers/page", classification="purchasing")["items"]} == {supplier_id(3), supplier_id(6)}


def test_supplier_links(client):
    path = f"/suppliers/{supplier_id(1)}/links"
    old = get(client, path)
    rows, info = walk(client, f"{path}/page")
    assert rows == old and info["total"] == len([i for i in range(1, N + 1) if i % 6 == 0])
    assert {r["erp_link"] for r in rows} == {"no_link", "link_with_cost", "link_without_cost"}
    got, _ = walk(client, f"{path}/page", sort="cost", order="desc")
    costs = [None if r["cost"] is None else D(r["cost"]) for r in got]
    known = [c for c in costs if c is not None]
    assert known == sorted(known, reverse=True) and costs[len(known):] == [None] * (len(costs) - len(known)) != []
    assert [r["cost_source"] for r in walk(client, f"{path}/page", source="manual")[0]] == ["manual"] * sum(r["cost_source"] == "manual" for r in old)


def test_review_items_reach_every_item(engine):
    seed(engine, 620)
    client = client_for(engine)
    assert len(get(client, "/suppliers/review-items")) == 500                                 # the old list keeps its limit
    rows, info = walk(client, "/suppliers/review-items/page")
    is_open = [i for i in range(1, 621) if i % 9]
    assert {r["id"] for r in rows} == {uid("item", i) for i in is_open} and info["total"] == info["total_all"] == len(is_open) > 500
    assert walk(client, "/suppliers/review-items/page", status="all")[1]["total"] == 620
    got, _ = walk(client, "/suppliers/review-items/page", sort="created", order="asc", kind="vat_conflict")
    assert [r["created_at"] for r in got] == sorted(r["created_at"] for r in rows if r["kind"] == "vat_conflict")
    assert all((r["supplier_name"] is None) == (r["supplier_id"] is None) for r in rows)


def test_proposal_lines(client):
    old = get(client, "/proposals/prop")
    rows, _ = walk(client, "/proposals/prop/lines")
    assert rows == old["lines"] and len(rows) == N
    gravity = {"low": 0, "medium": 1, "high": 2}
    for sort, value in {"risk": lambda r: gravity[r["risk"]], "total": lambda r: D(r["line_total"]), "unit_cost": lambda r: D(r["unit_cost_with_recargo"]), "qty": lambda r: r["qty"],
                        "sku": lambda r: r["sku"], "name": lambda r: plain(r["product_name"])}.items():
        for order in ("asc", "desc"):
            got, _ = walk(client, "/proposals/prop/lines", sort=sort, order=order)
            assert [r["id"] for r in got] == [r["id"] for r in ordered(rows, value, lambda r: r["sku"], lambda r: r["id"], order == "desc")], (sort, order)
    body = get(client, "/proposals/prop/lines", supplier_id=supplier_id(1), risk="low", modified="true")
    assert [r["id"] for r in body["items"]] == [r["id"] for r in rows if r["supplier_id"] == supplier_id(1) and r["risk"] == "low" and r["manual_override"]] != []
    exact = get(client, "/proposals/prop/lines", sku=rows[0]["sku"])
    assert {r["sku"] for r in exact["items"]} == {rows[0]["sku"]} and exact["page_info"]["total"] == sum(r["sku"] == rows[0]["sku"] for r in rows)
    assert get(client, "/proposals/prop/lines", sku=rows[0]["sku"][:-1])["items"] == []
    assert walk(client, "/proposals/prop/lines", modified="false")[1]["total"] == sum(not r["manual_override"] for r in rows)
    counts = {c["supplier_id"]: c["count"] for c in body["supplier_counts"]}                  # over all the lines, whatever the filters
    assert counts == {s: sum(r["supplier_id"] == s for r in rows) for s in {r["supplier_id"] for r in rows}} and sum(counts.values()) == N


def test_the_proposal_without_lines_keeps_everything_else(client):
    full, light = get(client, "/proposals/prop"), get(client, "/proposals/prop", lines="none")
    assert light == {**full, "lines": []} and full["supplier_groups"] and full["review_notes"] and full["lines"]


def test_a_line_edit_without_lines_answers_the_same_totals(api, engine):
    from proposal_support import generate

    c, _ = api
    pid = generate(c)
    line = c.get(f"/proposals/{pid}", headers=h("buyer")).json()["lines"][0]
    body = c.patch(f"/proposals/{pid}/lines/{line['id']}", params={"lines": "none"}, json={"qty": line["qty"] + 6}, headers=h("buyer")).json()
    full = c.get(f"/proposals/{pid}", headers=h("buyer")).json()
    assert body["lines"] == [] and full["lines"][0]["qty"] == line["qty"] + 6 and "warnings" in body
    assert {k: v for k, v in body.items() if k not in ("lines", "warnings")} == {k: v for k, v in full.items() if k != "lines"}


def test_scenario_lines(client):
    old = get(client, "/scenarios/scen")
    expected = [{**ln, "supplier_id": r["supplier_id"], "supplier_name": r["supplier_name"]} for r in old["results"] for ln in r["lines"]]
    rows, _ = walk(client, "/scenarios/scen/lines")
    assert rows == expected and len(rows) == N
    key = lambda r: f"{r['supplier_id']}:{r['variant_id']}"  # noqa: E731
    for sort, value in {"total": lambda r: D(r["line_total"]), "unit_cost": lambda r: D(r["unit_cost"]), "qty": lambda r: r["qty"]}.items():
        got, _ = walk(client, "/scenarios/scen/lines", sort=sort, order="desc")
        assert [key(r) for r in got] == [key(r) for r in ordered(rows, value, lambda r: r["sku"], key, True)], sort
    body = get(client, "/scenarios/scen/lines", supplier_id=supplier_id(2), page_size=200)
    assert body["items"] == [r for r in rows if r["supplier_id"] == supplier_id(2)] and sum(c["count"] for c in body["supplier_counts"]) == N
    light = get(client, "/scenarios/scen", lines="none")
    assert light == {**old, "results": [{**r, "lines": []} for r in old["results"]]}


def test_special_orders_with_and_without_page(client):
    old = get(client, "/special-orders", role="shop")
    assert set(old) == {"orders", "total", "page"} and (old["total"], old["page"], len(old["orders"])) == (N, 1, 50)
    rows, info = walk(client, "/special-orders", key="orders", role="shop")
    assert rows[:50] == old["orders"] and info["total"] == N
    states = ("pending_link", "pending", "in_proposal", "ordered", "received", "handed_over", "cancelled")
    none = lambda _r: None  # noqa: E731
    for sort, value in {"registered": lambda r: r["registered_at"], "needed": lambda r: r["date_needed"], "state": lambda r: min(states.index(ln["state"]) for ln in r["lines"])}.items():
        for order in ("asc", "desc"):
            got, _ = walk(client, "/special-orders", key="orders", role="shop", sort=sort, order=order)
            assert [r["id"] for r in got] == [r["id"] for r in ordered(rows, value, none, lambda r: r["id"], order == "desc")], (sort, order)
    received = get(client, "/special-orders", role="shop", page=1, page_size=25, state="received")
    assert received["total"] == received["page_info"]["total"] == get(client, "/special-orders", role="shop", state="received")["total"] and len(received["orders"]) == 25
    for role in ("viewer", "approver"):
        assert client.get("/special-orders", params={"page": 1}, headers=h(role)).status_code == 403


def test_a_search_never_reveals_a_blocked_customer(client):
    for params in ({"q": "bloqueado"}, {"q": "Cliente Bloqueado 3", "sort": "registered"}, {"q": "bloqueado", "state": "handed_over"}):
        body = get(client, "/special-orders", role="shop", page=1, **params)
        assert body["orders"] == [] and body["total"] == body["page_info"]["total"] == 0
    assert get(client, "/special-orders", role="shop", q="bloqueado")["total"] == 0
    assert walk(client, "/special-orders", key="orders", role="shop", q="cliente")[1]["total"] == sum(1 for i in range(1, N + 1) if i % 3)
    assert "Bloqueado" not in str(walk(client, "/special-orders", key="orders", role="shop")[0])


def test_a_list_does_not_query_once_per_row(engine):
    seed(engine, 60, n_suppliers=6)
    client, count = client_for(engine), []
    event.listen(engine, "before_cursor_execute", lambda *a: count.append(a[2]))

    def queries(path):
        count.clear()
        get(client, path)
        return len(count)

    paths = [*LISTS, "/suppliers", f"/suppliers/{supplier_id(1)}/links"]
    few = {p: queries(p) for p in paths}
    with engine.begin() as c:
        for t in reversed(metadata.sorted_tables):
            c.execute(t.delete())
    seed(engine, 600, n_suppliers=60)
    assert {p: queries(p) for p in paths} == few


def test_the_policy_audit_counts_the_matches_before_the_limit(client):
    client.put("/budget-caps", json={"period": "week", "scope": "global", "amount": "500.00"}, headers=h("buyer"))
    for n in (1, 2, 3):
        client.put("/policies/global/*", json={"min_units": n}, headers=h("buyer") if n == 1 else {**h("buyer"), "If-Match": f'"{n - 1}"'})
    body = get(client, "/policy-audit", role="admin", limit=2)
    assert set(body) == {"items", "total"} and len(body["items"]) == 2 and body["total"] == 4
    assert get(client, "/policy-audit", role="admin", limit=1, prefix="policy.")["total"] == 3
    assert get(client, "/policy-audit", role="admin", limit=5000)["total"] == 4
    assert client.get("/policy-audit", params={"limit": 5001}, headers=h("admin")).status_code == 422
    assert get(client, "/policy-audit", role="admin", prefix="demand.") == {"items": [], "total": 0}     # a kind this service does not own: nothing, never everything


def test_special_orders_still_take_a_one_character_search(client):
    """T113 (FR-035): the common rule of two characters came later than this list."""
    everything = get(client, "/special-orders", role="shop", page=1, page_size=25)
    assert 0 < get(client, "/special-orders", role="shop", page=1, page_size=25, q="s")["total"] <= everything["total"]

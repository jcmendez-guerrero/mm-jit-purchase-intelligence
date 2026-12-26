"""Feature 023 (T048): the paged reads at the gateway. It checks roles and the shape of the query, forwards, and never shows an ERP id; the owning service searches, sorts and pages."""

from functools import partial
from unittest.mock import AsyncMock

import httpx
import pytest
from db.roles import RoleStore
from fastapi.testclient import TestClient
from routes import policies
from routes.api import get_inventory_client, get_procurement_client
from routes.policies import get_forecast_client
from tests_support import admin_headers, headers_for

VIEWER = ["viewer"]
INFO = {"total": 1, "total_all": 2, "page": 1, "page_size": 50, "sort": None, "order": None, "version": "a", "changed": False}
# gateway path -> (service that owns it, its path, filters the web may send)
PAGED = {
    "/api/dashboard/risk/page": ("inv", "/risk/page", {"type": "stockout", "severity": "imminent", "warehouse_id": 1, "category": "A", "family": "Familia", "supplier_id": "s1"}),
    "/api/costs/page": ("proc", "/costs/page", {"supplier_id": "s1", "status": "stale"}),
    "/api/cost-writes/page": ("proc", "/cost-writes/page", {"status": "pending"}),
    "/api/suppliers/page": ("proc", "/suppliers/page", {"status": "active", "classification": "purchasing"}),
    "/api/suppliers/s1/links/page": ("proc", "/suppliers/s1/links/page", {"source": "erp"}),
    "/api/suppliers/review-items/page": ("proc", "/suppliers/review-items/page", {"kind": "merge", "status": "resolved"}),
    "/api/proposals/p1/lines": ("proc", "/proposals/p1/lines", {"supplier_id": "s1", "risk": "high", "modified": True, "sku": "SYN-1"}),
    "/api/scenarios/c1/lines": ("proc", "/scenarios/c1/lines", {"supplier_id": "s1"}),
}
# reads that answer as before unless ``page`` is present
OPTIONAL = {
    "/api/data-quality/import-errors": ("inv", "/review", {"reason": "zero_quantity"}),
    "/api/data-quality/sync-issues": ("inv", "/sync-issues", {"kind": "products"}),
    "/api/quality/portfolio/products": ("inv", "/quality/portfolio/products", {"bucket": "demand", "key": "smooth"}),
    "/api/dashboard/drilldown": ("inv", "/dashboard/drilldown", {"kind": "demand", "family": "Familia"}),
}
NEED = {"/api/quality/portfolio/products": {"bucket": "demand", "key": "smooth"}, "/api/dashboard/drilldown": {"kind": "demand"}}
ALL = {**PAGED, **OPTIONAL}


def _same(client, /):
    return client


def call(path, roles=VIEWER, params=None, method="GET", answer=None, raises=None, **kw):
    """The response and the three mocked services."""
    from main import app

    mocks = {n: AsyncMock() for n in ("inv", "proc", "fc")}
    for m in mocks.values():
        m.forward.return_value = answer if answer is not None else {"page_info": INFO, "items": []}
        m.forward.side_effect = raises
    for dep, n in ((get_inventory_client, "inv"), (get_procurement_client, "proc"), (get_forecast_client, "fc")):
        app.dependency_overrides[dep] = partial(_same, mocks[n])
    try:
        return TestClient(app).request(method, path, params=params, headers=headers_for("u-1", roles), **kw), mocks
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("path", ALL)
def test_the_query_and_the_filters_reach_the_owning_service(path):
    owner, target, filters = ALL[path]
    query = {"page": 3, "page_size": 100, "q": "  sin  ", "sort": "sku", "order": "desc", "version": "abc"}
    res, mocks = call(path, params={**query, **{k: str(v).lower() if v is True else v for k, v in filters.items()}})
    assert res.status_code == 200, res.text
    mocks[owner].forward.assert_awaited_once()
    sent = mocks[owner].forward.await_args
    assert sent.args == ("GET", target) and sent.kwargs["params"] == {**query, "q": "sin", **filters} and sent.kwargs["roles"] == VIEWER
    assert not any(m.forward.called for n, m in mocks.items() if n != owner)


@pytest.mark.parametrize("path", ALL)
@pytest.mark.parametrize("bad", [{"page": 0}, {"page_size": 30}, {"page_size": 500}, {"q": "a"}, {"q": "a" * 61}, {"order": "desc"}, {"sort": "sku", "order": "up"}, {"version": "x" * 41}])
def test_a_malformed_query_is_refused_before_any_service_is_called(path, bad):
    res, mocks = call(path, params={"page": 1, **NEED.get(path, {}), **bad})
    assert res.status_code == 422 and not any(m.forward.called for m in mocks.values())


@pytest.mark.parametrize(("status", "body", "code"), [(403, {"detail": "role_not_allowed"}, "role_not_allowed"), (422, {"detail": "request_invalid"}, "request_invalid"),
                                                      (422, {"detail": [{"loc": ["query", "status"], "input": "x"}]}, "request_invalid")])
@pytest.mark.parametrize("path", ALL)
def test_a_refusal_of_the_service_reaches_the_browser_with_its_code(path, status, body, code):
    req = httpx.Request("GET", "http://service")
    refusal = httpx.HTTPStatusError("x", request=req, response=httpx.Response(status, request=req, json=body))
    res, _ = call(path, params={"page": 1, "sort": "sku", **NEED.get(path, {})}, raises=refusal)
    assert res.status_code == status and res.json() == {"detail": code}


@pytest.mark.parametrize("path", [p for p in ALL if p != "/api/dashboard/drilldown"])
def test_no_erp_id_reaches_the_browser(path):
    row = {"sku": "SYN-000001", "variant_id": 7, "product_id": 8, "name": "Producto Sintetico"}
    res, _ = call(path, params={"page": 1, **NEED.get(path, {})}, answer={"page_info": INFO, "items": [row]})
    assert res.json() == {"page_info": INFO, "items": [{"sku": "SYN-000001", "name": "Producto Sintetico"}]}


@pytest.mark.parametrize("path", PAGED)
def test_every_office_role_reads_and_a_shop_only_user_does_not(path):
    for role in ("viewer", "buyer", "approver", "admin"):
        assert call(path, [role])[0].status_code == 200
    res, mocks = call(path, ["shop"])
    assert res.status_code == 403 and not any(m.forward.called for m in mocks.values())


def test_without_page_the_extended_reads_ask_the_service_as_before():
    res, mocks = call("/api/quality/portfolio/products", params={"bucket": "demand", "key": "smooth", "limit": 20, "offset": 40})
    assert res.status_code == 200 and mocks["inv"].forward.await_args.kwargs["params"] == {"bucket": "demand", "key": "smooth", "limit": 20, "offset": 40}
    _, mocks = call("/api/dashboard/drilldown", params={"kind": "demand", "limit": 20, "offset": 40})
    assert mocks["inv"].forward.await_args.kwargs["params"] == {"kind": "demand", "limit": 20, "offset": 40}
    _, mocks = call("/api/dashboard/drilldown", params={"kind": "demand", "limit": 20, "offset": 40, "page": 2})
    assert mocks["inv"].forward.await_args.kwargs["params"] == {"kind": "demand", "page": 2, "page_size": 50}          # page wins over offset


def test_the_word_page_is_never_read_as_a_supplier_id():
    _, mocks = call("/api/suppliers/page")
    assert mocks["proc"].forward.await_args.args == ("GET", "/suppliers/page")
    _, mocks = call("/api/suppliers/review-items/page")
    assert mocks["proc"].forward.await_args.kwargs["params"]["status"] == "open"


def test_the_panel_can_leave_out_the_full_alert_list():
    res, mocks = call("/api/dashboard/overview", params={"risks": "none"}, answer={})
    assert res.status_code == 200 and "risks" not in res.json() and "/risk" not in [c.args[1] for c in mocks["inv"].forward.await_args_list]
    res, mocks = call("/api/dashboard/overview", answer={})
    assert res.json()["risks"]["ok"] and "/risk" in [c.args[1] for c in mocks["inv"].forward.await_args_list]
    assert call("/api/dashboard/overview", params={"risks": "some"})[0].status_code == 422


def test_the_detail_of_a_proposal_or_a_scenario_can_leave_out_the_lines(monkeypatch):
    seen = []

    async def answer(_base, method, path, *, params=None, **_):
        seen.append((method, path, params))
        return httpx.Response(200, json={"id": "p1"}, request=httpx.Request(method, "http://service"))

    monkeypatch.setattr("clients.base._read_with_one_retry", answer)
    monkeypatch.setenv("MMI_TEST_SERVICE_TOKEN", "synthetic")
    from main import app

    client, headers = TestClient(app), headers_for("u-1", ["viewer", "buyer"])
    for path in ("/proposals/p1", "/scenarios/c1"):
        assert client.get(f"/api{path}?lines=none", headers=headers).status_code == 200
        assert client.get(f"/api{path}", headers=headers).status_code == 200
        assert client.get(f"/api{path}?lines=all", headers=headers).status_code == 422
        assert seen == [("GET", path, {"lines": "none"}), ("GET", path, None)]
        seen.clear()


def test_saving_a_line_can_leave_out_the_lines_of_the_answer():
    from main import app

    proc = AsyncMock()
    proc.edit_proposal_line.return_value = {"id": "p1"}
    app.dependency_overrides[get_procurement_client] = lambda: proc
    try:
        res = TestClient(app).put("/api/proposals/p1/lines/l1?lines=none", json={"qty": 2}, headers=headers_for("buyer-1", ["viewer", "buyer"]))
    finally:
        app.dependency_overrides.clear()
    assert res.status_code == 200 and proc.edit_proposal_line.await_args.kwargs["lines"] == "none"


def test_the_demand_of_one_product_is_asked_by_sku():
    res, mocks = call("/api/dashboard/skus/SYN-000001/demand", params={"date_from": "2023-11-10", "date_to": "2026-11-09"}, answer={"sku": "SYN-000001"})
    assert res.status_code == 200
    assert mocks["inv"].forward.await_args.args == ("GET", "/dashboard/skus/SYN-000001/demand")
    assert mocks["inv"].forward.await_args.kwargs["params"] == {"date_from": "2023-11-10", "date_to": "2026-11-09"}
    assert call("/api/dashboard/skus/a%20b/demand")[0].status_code == 422
    assert call("/api/dashboard/skus/SYN-000001/demand", ["shop"])[0].status_code == 403


def test_special_orders_take_the_page_size_and_the_order():
    _, mocks = call("/api/special-orders", ["shop"], params={"state": "ordered", "sort": "needed", "order": "desc", "page": 2, "page_size": 25, "version": "v"})
    assert mocks["proc"].forward.await_args.kwargs["params"] == {"state": "ordered", "sort": "needed", "order": "desc", "page": 2, "page_size": 25, "version": "v"}
    _, mocks = call("/api/special-orders", ["shop"], params={"state": "ordered", "q": "a"})           # no page: the old call, which takes a one-character search
    assert mocks["proc"].forward.await_args.kwargs["params"] == {"state": "ordered", "q": "a"}
    for bad in ({"page_size": 30}, {"order": "asc"}, {"sort": "needed", "order": "up"}):
        assert call("/api/special-orders", ["shop"], params=bad)[0].status_code == 422


def test_the_quarantine_is_paged_as_json_only_and_a_file_keeps_every_row():
    from main import app

    fc = AsyncMock()
    fc.forward_raw.return_value = httpx.Response(200, json={"rows": []})
    app.dependency_overrides[get_forecast_client] = lambda: fc
    try:
        client, h = TestClient(app), headers_for("u-1", VIEWER)
        for query, sent in (("?page=2&page_size=25&reason=import_unknown_sku&sort=row", {"format": "json", "page": 2, "page_size": 25, "reason": "import_unknown_sku", "sort": "row", "order": "asc"}),
                            ("", {"format": "json"}), ("?format=csv&page=2", {"format": "csv"})):
            assert client.get(f"/api/imports/d1/quarantine{query}", headers=h).status_code == 200
            assert fc.forward_raw.await_args.kwargs["params"] == sent
    finally:
        app.dependency_overrides.clear()


# --- access audit: numbered pages cut in SQL

def fill(store: RoleStore, n: int, start: int = 0) -> None:
    for i in range(start, start + n):
        (store.record_refusal if i % 5 == 0 else store.record_action)(f"user-{i % 3}", "access.refused" if i % 5 == 0 else "admin.rerun", f"subject-{i}")


def audit(**params):
    from main import app

    res = TestClient(app).get("/api/admin/audit", params=params, headers=admin_headers())
    return res if res.status_code != 200 else res.json()


def test_every_audit_entry_is_on_exactly_one_page(role_store):
    fill(role_store, 130)
    pages = [audit(page=p, page_size=50) for p in (1, 2, 3)]
    ids = [i["id"] for p in pages for i in p["items"]]
    assert ids == list(range(130, 0, -1)) and [len(p["items"]) for p in pages] == [50, 50, 30]
    assert pages[0]["page_info"] == {"total": 130, "total_all": 130, "page": 1, "page_size": 50, "sort": None, "order": None, "version": "130", "changed": False}
    assert audit(page=99, page_size=50)["page_info"]["page"] == 3                                    # past the end: the last page
    assert [i["id"] for i in audit(page=1, page_size=25, sort="time", order="asc")["items"]] == list(range(1, 26))
    refused = audit(page=1, outcome="refused")
    assert refused["page_info"]["total"] == 26 and refused["page_info"]["total_all"] == 130 and {i["outcome"] for i in refused["items"]} == {"refused"}


def test_audit_pages_stay_fixed_while_entries_arrive_and_the_change_is_said(role_store):
    fill(role_store, 120)
    first = audit(page=1, page_size=50)
    before = audit(page=2, page_size=50, version=first["page_info"]["version"])
    fill(role_store, 7, start=120)
    after = audit(page=2, page_size=50, version=first["page_info"]["version"])
    assert after["items"] == before["items"] and after["page_info"]["total"] == 120
    assert not before["page_info"]["changed"] and after["page_info"]["changed"]
    fresh = audit(page=1, page_size=50)
    assert fresh["page_info"]["total"] == 127 and fresh["page_info"]["version"] == "127" and not fresh["page_info"]["changed"]


def test_an_empty_audit_has_one_empty_page(role_store):
    got = audit(page=4)
    assert got["items"] == [] and got["page_info"]["page"] == 1 and got["page_info"]["version"] == "0" and got["page_info"]["total"] == 0


@pytest.mark.parametrize("bad", [{"q": "user"}, {"sort": "actor"}, {"version": "abc"}, {"version": "9" * 19}, {"page_size": 10}])
def test_the_audit_refuses_what_it_cannot_do(role_store, bad):
    assert audit(page=1, **bad).status_code == 422


# --- policy history: three services and the gateway's own refusals

class Source:
    """A service with ``n`` policy changes, one a minute, that answers like the real one: newest first, limited, with the total."""

    def __init__(self, n: int, name: str):
        self.rows = [{"at": f"2026-10-{1 + i // 1440:02d}T{i // 60 % 24:02d}:{i % 60:02d}:00+00:00", "actor": name, "action": "policy.saved", "entity": "policy", "entity_id": str(i), "outcome": "accepted"} for i in range(n)][::-1]
        self.limits: list[int] = []

    async def forward(self, _method, _path, *, params, **_):
        assert params["limit"] <= 5000
        self.limits.append(params["limit"])
        rows = [r for r in self.rows if params.get("prefix", "") in ("", "policy.")]
        return {"items": rows[:params["limit"]], "total": len(rows)}


def history(sources, **params):
    from main import app

    for dep, s in zip((get_procurement_client, get_inventory_client, get_forecast_client), sources, strict=True):
        app.dependency_overrides[dep] = partial(_same, s)
    try:
        res = TestClient(app).get("/api/policy-audit", params=params, headers=headers_for("admin-1", ["viewer", "admin"]))
    finally:
        app.dependency_overrides.clear()
    return res.json() if res.status_code == 200 else res


def test_the_policy_history_counts_everything_and_every_page_is_exact(role_store):
    for i in range(30):
        role_store.record_refusal("viewer-1", "access.refused", "PUT /api/policies/global/*", after={"reason": "forbidden_missing_role", "n": i})
    role_store.record_refusal("viewer-1", "access.refused", "GET /api/admin/audit")                  # not a policy path
    sources = [Source(n, name) for n, name in ((300, "p"), (140, "i"), (10, "f"))]
    expected = sorted((r for s in sources for r in s.rows), key=lambda r: r["at"], reverse=True)
    first = history(sources, page_size=100)
    assert first["total"] == 480 and first["reachable"] == 5 and first["truncated"] == [] and first["page_info"]["total"] == 480
    items = [i for p in range(1, 6) for i in history(sources, page=p, page_size=100)["items"]]
    assert len(items) == 480 and [i["outcome"] for i in items[:30]] == ["refused"] * 30 and items[0]["reason_code"] == "forbidden_missing_role"
    assert [i["at"] for i in items[30:]] == [r["at"] for r in expected]
    assert history(sources, page=50, page_size=100)["page"] == 5


def test_only_the_rows_a_page_needs_are_asked_for(role_store):
    s = [Source(300, "p"), Source(0, "i"), Source(0, "f")]
    history(s, page=2, page_size=25)
    assert s[0].limits == [50]


def test_the_last_reachable_page_respects_the_limit_of_the_sources(role_store):
    s = [Source(6000, "p"), Source(10, "i"), Source(0, "f")]
    got = history(s, page=1000, page_size=200)
    assert got["total"] == 6010 and got["truncated"] == ["procurement"] and got["reachable"] == 25 and got["page"] == 25 and len(got["items"]) == 200


def test_a_filter_keeps_the_count_of_the_whole_history(role_store):
    role_store.record_refusal("viewer-1", "access.refused", "PUT /api/policies/global/*")
    s = [Source(300, "p"), Source(0, "i"), Source(0, "f")]
    info = history(s, scope="access")["page_info"]
    assert (info["total"], info["total_all"]) == (1, 301)
    info = history(s, scope="policy", outcome="accepted")["page_info"]
    assert (info["total"], info["total_all"]) == (300, 301)


def test_the_history_says_when_it_changed(role_store):
    s = [Source(60, "p"), Source(0, "i"), Source(0, "f")]
    v = history(s)["page_info"]["version"]
    assert not history(s, page=2, version=v)["page_info"]["changed"]
    s[0] = Source(61, "p")
    assert history(s, page=2, version=v)["page_info"]["changed"]
    assert history(s, page_size=30).status_code == 422


def test_the_refusals_are_filtered_in_the_database(role_store):
    from datetime import UTC, datetime

    from audit import append

    with role_store.engine.begin() as conn:
        for day in (1, 2, 3):
            append(conn, "viewer-1", "access.refused", "access", "PUT /api/budget-caps", now=datetime(2026, 11, day, tzinfo=UTC))
        append(conn, "viewer-1", "access.refused", "access", "GET /api/costs", now=datetime(2026, 11, 2, tzinfo=UTC))
    rows, total = role_store.refusals(policies.POLICY_PATHS, 1, since=datetime(2026, 11, 2, tzinfo=UTC))
    assert total == 2 and [r["ts"] for r in rows] == ["2026-11-03T00:00:00+00:00"]


def test_the_new_answers_match_their_schemas(role_store):
    import json
    from pathlib import Path

    import jsonschema
    from referencing import Registry, Resource

    dto = Path(__file__).resolve().parents[3] / "packages/contracts/dto"
    load = lambda n: json.loads((dto / f"{n}.v1.schema.json").read_text(encoding="utf-8"))           # noqa: E731
    info, page = load("page_info"), load("policy_audit_page")
    registry = Registry().with_resources([(u, Resource.from_contents(info)) for u in ("page_info.v1.schema.json", "mmi/dto/page_info.v1.schema.json", info["$id"])])
    role_store.record_refusal("viewer-1", "access.refused", "PUT /api/policies/global/*")
    jsonschema.Draft202012Validator(page, registry=registry).validate(history([Source(3, "p"), Source(0, "i"), Source(0, "f")]))
    jsonschema.validate(audit(page=1)["page_info"], info)

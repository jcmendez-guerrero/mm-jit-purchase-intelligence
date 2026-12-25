"""T045 (feature 022, US2): customer routes, fresh second factor, admin-only erasure and blocked view, masked duplicates."""

from unittest.mock import AsyncMock

import httpx
from test_special_order_routes import call
from tests_support import headers_for

SHOP = ["shop"]


def test_search_and_detail_for_order_roles_only(role_store):
    proc = AsyncMock()
    proc.forward.return_value = {"matches": []}
    for roles in (SHOP, ["viewer", "buyer"], ["viewer", "admin"]):
        assert call("GET", "/api/customers/search?q=ana", headers_for("u", roles), proc).status_code == 200
    assert call("GET", "/api/customers/search?q=ana", headers_for("u", ["viewer", "approver"]), proc).status_code == 403
    assert call("GET", "/api/customers/501", headers_for("u", SHOP), proc).status_code == 200


def test_creation_needs_a_fresh_second_factor(role_store):
    proc = AsyncMock()
    proc.forward.return_value = {"customer_ref": 777, "name": "Nueva"}
    stale = call("POST", "/api/customers", headers_for("u", SHOP, mfa_age_seconds=900), proc, json={"name": "Nueva", "phone": "600000099"})
    assert (stale.status_code, stale.json()["detail"]) == (403, "auth_mfa_stale")
    proc.forward.assert_not_called()
    assert call("POST", "/api/customers", headers_for("u", SHOP), proc, json={"name": "Nueva", "phone": "600000099"}).status_code == 201


def test_a_probable_duplicate_passes_only_masked_matches(role_store):
    proc = AsyncMock()
    body = {"detail": "customer_probable_duplicate", "matches": [{"customer_ref": 501, "name": "Ana", "phone_masked": "••••001", "email_masked": None,
                                                                  "phone": "600000001", "notes": "x"}, {"customer_ref": "bad"}]}
    proc.forward.side_effect = httpx.HTTPStatusError("409", request=httpx.Request("POST", "http://p"), response=httpx.Response(409, json=body))
    r = call("POST", "/api/customers", headers_for("u", SHOP), proc, json={"name": "Ana", "phone": "600000001"})
    assert r.status_code == 409 and r.json()["matches"] == [{"customer_ref": 501, "name": "Ana", "phone_masked": "••••001", "email_masked": None}]


def test_erasure_and_blocked_view_are_admin_only_and_remind_about_siweb(role_store):
    proc = AsyncMock()
    proc.forward.return_value = {"blocked_orders": 2}
    assert call("POST", "/api/admin/customers/501/erasure", headers_for("u", SHOP), proc).status_code == 403
    r = call("POST", "/api/admin/customers/501/erasure", headers_for("a", ["viewer", "admin"]), proc)
    assert r.json() == {"blocked_orders": 2, "siweb_contact": "handle_in_siweb"}
    assert call("POST", "/api/admin/special-orders/o1/customer", headers_for("u", ["viewer", "buyer"]), proc, json={"reason": "legal_claim"}).status_code == 403
    assert call("POST", "/api/admin/special-orders/o1/customer", headers_for("a", ["viewer", "admin"]), proc, json={"reason": "legal_claim"}).status_code == 200


def test_a_siweb_outage_keeps_its_own_code_so_staff_know_the_order_can_go_on_without_a_customer(role_store):
    proc = AsyncMock()
    for body, expected in (({"detail": "customers_unavailable"}, (503, "customers_unavailable")), ({"detail": "other"}, (502, "downstream_unavailable"))):
        proc.forward.side_effect = httpx.HTTPStatusError("503", request=httpx.Request("GET", "http://p"), response=httpx.Response(503, json=body))
        r = call("GET", "/api/customers/search?q=ana", headers_for("u", SHOP), proc)
        assert (r.status_code, r.json()["detail"]) == expected

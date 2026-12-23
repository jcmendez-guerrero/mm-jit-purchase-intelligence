"""T020 (feature 022): special-order routes for shop, buyer and admin; the idempotency key is forwarded; no Siweb id reaches the browser."""

from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from routes.api import get_procurement_client
from tests_support import headers_for

ORDER = {"id": "o1", "version": 1, "customer_state": "none", "lines": [{"id": "l1", "sku": "SYN-1", "qty": 2, "state": "pending"}]}


def call(method, path, headers, proc, **kw):
    from main import app

    app.dependency_overrides[get_procurement_client] = lambda: proc
    try:
        return TestClient(app).request(method, path, headers=headers, **kw)
    finally:
        app.dependency_overrides.clear()


def test_shop_buyer_and_admin_register_and_the_key_is_forwarded(role_store):
    for user, roles in (("shop-1", ["shop"]), ("buyer-1", ["viewer", "buyer"]), ("admin-1", ["viewer", "admin"])):
        proc = AsyncMock()
        proc.forward.return_value = ORDER
        r = call("POST", "/api/special-orders", {**headers_for(user, roles), "Idempotency-Key": "k-123"}, proc, json={"lines": [{"sku": "SYN-1", "qty": 2}]})
        assert r.status_code == 201 and r.json() == ORDER
        kw = proc.forward.call_args.kwargs
        assert proc.forward.call_args.args == ("POST", "/special-orders") and kw["extra_headers"] == {"Idempotency-Key": "k-123"} and kw["user_id"] == user
        assert "variant_id" not in r.text


def test_viewers_and_approvers_are_refused(role_store):
    proc = AsyncMock()
    for roles in (["viewer"], ["viewer", "approver"]):
        assert call("POST", "/api/special-orders", headers_for("x", roles), proc, json={"lines": []}).status_code == 403
        assert call("GET", "/api/special-orders/o1", headers_for("x", roles), proc).status_code == 403
    proc.forward.assert_not_called()


def test_read_and_edit_are_forwarded(role_store):
    proc = AsyncMock()
    proc.forward.return_value = ORDER
    assert call("GET", "/api/special-orders/o1", headers_for("shop-1", ["shop"]), proc).json() == ORDER
    call("PATCH", "/api/special-orders/o1", headers_for("shop-1", ["shop"]), proc, json={"version": 1, "quantities": {"l1": 3}})
    assert proc.forward.call_args.args == ("PATCH", "/special-orders/o1") and proc.forward.call_args.kwargs["json"] == {"version": 1, "quantities": {"l1": 3}}


def test_product_search_is_forwarded_for_shop(role_store):
    proc = AsyncMock()
    proc.forward.return_value = {"products": [{"sku": "SYN-1", "name": "Pienso sintetico"}]}
    r = call("GET", "/api/special-orders/products?q=syn", headers_for("shop-1", ["shop"]), proc)
    assert r.status_code == 200 and proc.forward.call_args.kwargs["params"] == {"q": "syn"}


def test_list_and_state_actions_are_forwarded_and_linking_is_for_buyers(role_store):
    proc = AsyncMock()
    proc.forward.return_value = {"orders": [], "total": 0, "page": 1}
    shop = headers_for("shop-1", ["shop"])
    assert call("GET", "/api/special-orders?state=received&q=syn", shop, proc).status_code == 200
    assert proc.forward.call_args.kwargs["params"] == {"state": "received", "q": "syn", "page": 1}
    for path, body in (("/api/special-orders/o1/lines/l1/received", {"qty": 1}), ("/api/special-orders/o1/lines/l1/handed-over", None),
                       ("/api/special-orders/o1/cancel", {"version": 1, "confirm": True})):
        assert call("POST", path, shop, proc, json=body).status_code == 200
        assert proc.forward.call_args.args[1] == path.removeprefix("/api")
    assert call("POST", "/api/special-orders/o1/lines/l1/link", shop, proc, json={"sku": "SYN-1"}).status_code == 403
    assert call("POST", "/api/special-orders/o1/lines/l1/link", headers_for("b", ["viewer", "buyer"]), proc, json={"sku": "SYN-1"}).status_code == 200


def test_the_attention_list_is_for_buyers_and_admins(role_store):
    proc = AsyncMock()
    proc.forward.return_value = {"lines": []}
    assert call("GET", "/api/special-orders/attention", headers_for("u", ["shop"]), proc).status_code == 403
    assert call("GET", "/api/special-orders/attention", headers_for("u", ["viewer", "buyer"]), proc).json() == {"lines": []}


def test_product_stock_and_customer_status_are_not_taken_for_ids(role_store):
    proc = AsyncMock()
    proc.forward.return_value = {"sku": "SYN-1", "stock": None}
    shop = headers_for("shop-1", ["shop"])
    assert call("GET", "/api/special-orders/products/stock?sku=SYN-1", shop, proc).status_code == 200
    assert proc.forward.call_args.args == ("GET", "/special-orders/products/stock") and proc.forward.call_args.kwargs["params"] == {"sku": "SYN-1"}
    proc.forward.return_value = {"enabled": False}
    assert call("GET", "/api/customers/status", shop, proc).json() == {"enabled": False}
    assert proc.forward.call_args.args == ("GET", "/customers/status")
    for path in ("/api/special-orders/products/stock?sku=SYN-1", "/api/customers/status"):
        assert call("GET", path, headers_for("v", ["viewer"]), proc).status_code == 403

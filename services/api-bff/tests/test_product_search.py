"""Feature 023 (T081, T084): the product search of the command palette. Office roles only; inventory finds the products, the gateway checks the shape."""

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from routes.api import get_inventory_client
from tests_support import headers_for

FOUND = {"total": 31, "products": [{"sku": "SYN-000001", "name": "Producto Sintetico", "origin": "erp"}]}


def search(q, roles=("viewer",), answer=FOUND):
    from main import app

    inv = AsyncMock()
    inv.forward.return_value = answer
    app.dependency_overrides[get_inventory_client] = lambda: inv
    try:
        return TestClient(app).get("/api/products/search", params={} if q is None else {"q": q}, headers=headers_for("u-1", list(roles))), inv
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("role", ["viewer", "buyer", "approver", "admin"])
def test_the_roles_of_the_product_page_can_search(role):
    res, inv = search("  sintetico ", [role])
    assert res.status_code == 200 and res.json() == FOUND
    assert inv.forward.await_args.args == ("GET", "/products/search") and inv.forward.await_args.kwargs["params"] == {"q": "sintetico"}


def test_a_shop_only_user_cannot_search():
    res, inv = search("sintetico", ["shop"])
    assert res.status_code == 403
    inv.forward.assert_not_called()


@pytest.mark.parametrize("q", [None, "", "ab", " ab ", "a" * 61, "abc\tdef"])
def test_a_search_that_is_too_short_long_or_not_text_is_refused_before_the_service(q):
    res, inv = search(q)
    assert res.status_code == 422
    inv.forward.assert_not_called()


def test_an_internal_id_never_reaches_the_browser():
    res, _ = search("sintetico", answer={"total": 1, "products": [{"sku": "SYN-000001", "name": None, "origin": "erp", "variant_id": 1, "product_id": 2}]})
    assert res.json()["products"] == [{"sku": "SYN-000001", "name": None, "origin": "erp"}]

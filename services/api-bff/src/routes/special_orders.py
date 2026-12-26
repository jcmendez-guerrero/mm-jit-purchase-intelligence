"""Special-order routes (feature 022). Shop employees, buyers and admins; SKU in, SKU out. The BFF forwards the user and the Idempotency-Key."""

from __future__ import annotations

from typing import Any

from auth.session import SessionData
from clients.procurement import ProcurementClient
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from mmi_common.paging import PAGE_SIZES
from routes.api import get_procurement_client
from routes.rbac import require_fresh_mfa, require_roles

router = APIRouter(prefix="/special-orders")
ORDER_ROLES = ("shop", "buyer", "admin")


@router.post("", status_code=201)
async def create(body: dict[str, Any], idempotency_key: str | None = Header(default=None, max_length=80), session: SessionData = Depends(require_roles(*ORDER_ROLES)),
                 proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    extra = {"Idempotency-Key": idempotency_key} if idempotency_key else None
    return await proc.forward("POST", "/special-orders", json=body, user_id=session.user_id, roles=session.roles, extra_headers=extra)


@router.get("")
async def listing(state: str | None = Query(default=None, max_length=14), q: str | None = Query(default=None, max_length=60), page: int | None = Query(default=None, ge=1),
                  page_size: int | None = None, sort: str | None = Query(default=None, max_length=20), order: str | None = Query(default=None, pattern="^(asc|desc)$"),
                  version: str | None = Query(default=None, max_length=40),
                  session: SessionData = Depends(require_roles(*ORDER_ROLES)), proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    if (page_size is not None and page_size not in PAGE_SIZES) or (order and not sort):
        raise HTTPException(422, "request_invalid")
    params = {k: v for k, v in {"state": state, "q": q, "page": page, "page_size": page_size, "sort": sort, "order": order, "version": version}.items() if v}
    return await proc.forward("GET", "/special-orders", params=params, user_id=session.user_id, roles=session.roles)


@router.post("/{order_id}/lines/{line_id}/link")
async def link(order_id: str, line_id: str, body: dict[str, Any], session: SessionData = Depends(require_roles("buyer", "admin")),
               proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("POST", f"/special-orders/{order_id}/lines/{line_id}/link", json=body, user_id=session.user_id, roles=session.roles)


@router.post("/{order_id}/lines/{line_id}/received")
async def received(order_id: str, line_id: str, body: dict[str, Any], session: SessionData = Depends(require_roles(*ORDER_ROLES)),
                   proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("POST", f"/special-orders/{order_id}/lines/{line_id}/received", json=body, user_id=session.user_id, roles=session.roles)


@router.post("/{order_id}/lines/{line_id}/handed-over")
async def handed_over(order_id: str, line_id: str, session: SessionData = Depends(require_roles(*ORDER_ROLES)),
                      proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("POST", f"/special-orders/{order_id}/lines/{line_id}/handed-over", json={}, user_id=session.user_id, roles=session.roles)


@router.post("/{order_id}/cancel")
async def cancel(order_id: str, body: dict[str, Any], session: SessionData = Depends(require_roles(*ORDER_ROLES)),
                 proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("POST", f"/special-orders/{order_id}/cancel", json=body, user_id=session.user_id, roles=session.roles)


@router.get("/attention")
async def attention(session: SessionData = Depends(require_roles("buyer", "admin")), proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("GET", "/special-orders/attention", user_id=session.user_id, roles=session.roles)


@router.get("/products")
async def products(q: str = Query(min_length=2, max_length=60), session: SessionData = Depends(require_roles(*ORDER_ROLES)),
                   proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("GET", "/special-orders/products", params={"q": q}, user_id=session.user_id, roles=session.roles)


@router.get("/products/stock")
async def product_stock(sku: str = Query(min_length=1, max_length=60), session: SessionData = Depends(require_roles(*ORDER_ROLES)),
                        proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("GET", "/special-orders/products/stock", params={"sku": sku}, user_id=session.user_id, roles=session.roles)


@router.get("/{order_id}")
async def read(order_id: str, session: SessionData = Depends(require_roles(*ORDER_ROLES)), proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("GET", f"/special-orders/{order_id}", user_id=session.user_id, roles=session.roles)


@router.patch("/{order_id}")
async def edit(order_id: str, body: dict[str, Any], session: SessionData = Depends(require_roles(*ORDER_ROLES)),
               proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("PATCH", f"/special-orders/{order_id}", json=body, user_id=session.user_id, roles=session.roles)


customers_router = APIRouter()


@customers_router.get("/customers/search")
async def customer_search(q: str = Query(min_length=2, max_length=80), session: SessionData = Depends(require_roles(*ORDER_ROLES)),
                          proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("GET", "/customers/search", params={"q": q}, user_id=session.user_id, roles=session.roles)


@customers_router.get("/customers/status")
async def customer_status(session: SessionData = Depends(require_roles(*ORDER_ROLES)), proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("GET", "/customers/status", user_id=session.user_id, roles=session.roles)


@customers_router.get("/customers/{ref}")
async def customer_detail(ref: int, session: SessionData = Depends(require_roles(*ORDER_ROLES)), proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("GET", f"/customers/{ref}", user_id=session.user_id, roles=session.roles)


@customers_router.post("/customers", status_code=201)
async def customer_create(body: dict[str, Any], session: SessionData = Depends(require_roles(*ORDER_ROLES)), _fresh: SessionData = Depends(require_fresh_mfa()),
                          proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("POST", "/customers", json=body, user_id=session.user_id, roles=session.roles)


@customers_router.post("/admin/customers/{ref}/erasure")
async def customer_erasure(ref: int, session: SessionData = Depends(require_roles("admin")), _fresh: SessionData = Depends(require_fresh_mfa()),
                           proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    out = await proc.forward("POST", f"/admin/customers/{ref}/erasure", json={}, user_id=session.user_id, roles=session.roles)
    return {**out, "siweb_contact": "handle_in_siweb"}         # the contact in Siweb is deleted or kept there, by a person (FR-018)


@customers_router.post("/admin/special-orders/{order_id}/customer")
async def blocked_customer(order_id: str, body: dict[str, Any], session: SessionData = Depends(require_roles("admin")),
                           _fresh: SessionData = Depends(require_fresh_mfa()), proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("POST", f"/admin/special-orders/{order_id}/customer", json=body, user_id=session.user_id, roles=session.roles)

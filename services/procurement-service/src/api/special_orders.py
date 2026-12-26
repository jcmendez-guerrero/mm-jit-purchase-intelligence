"""Special-order endpoints (feature 022, contracts/special-orders-api.md). Called by api-bff on behalf of a shop employee, buyer or admin."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from mmi_common.paging import checked
from pydantic import BaseModel, Field
from special_orders import SpecialOrderError, customers, reserved_received
from special_orders.orders import NewLine, create_order, edit_order, get_order, order_json, resolve_sku
from special_orders.retention import admin_view, erase_customer
from special_orders.states import (
    attention,
    cancel,
    flag_missing_customer,
    hand_over,
    link_line,
    list_orders,
    mark_received,
    page_orders,
)
from sqlalchemy import func, select
from sqlalchemy.engine import Connection, Engine

from api.costs import get_engine

ORDER_ROLES = frozenset({"shop", "buyer", "admin"})


class LineIn(BaseModel):
    qty: int = Field(ge=1, le=100_000)
    sku: str | None = Field(default=None, max_length=60)
    description: str | None = Field(default=None, max_length=120)


class OrderIn(BaseModel):
    lines: list[LineIn] = Field(min_length=1, max_length=50)
    date_needed: date | None = None


class LinkIn(BaseModel):
    sku: str = Field(min_length=1, max_length=60)


class ReceivedIn(BaseModel):
    qty: int = Field(ge=1, le=100_000)


class CancelIn(BaseModel):
    version: int = Field(ge=1)
    line_ids: list[str] | None = Field(default=None, max_length=50)
    confirm: bool = False


class CustomerIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=120)
    confirm_no_duplicate: bool = False


class ReasonIn(BaseModel):
    reason: str = Field(pattern="^(legal_claim|authority_request)$")


class OrderPatch(BaseModel):
    version: int = Field(ge=1)
    customer_ref: int | None = Field(default=None, ge=1)
    quantities: dict[str, int] = Field(default_factory=dict, max_length=50)
    date_needed: date | None = None


def _stock(app: FastAPI, conn: Connection, variant_ids: set[int]) -> dict[int, dict[str, Any]]:
    """FR-005: available stock and its date, less units already kept for other orders. Unknown when the snapshot cannot be read."""
    provider = getattr(app.state, "inputs_provider", None)
    source = getattr(provider, "stock", None)
    if source is None or not variant_ids:
        return {}
    try:
        snap = source.fetch()                # shortcut: reads the whole stock export; use a per-variant inventory read if registration gets slow
    except Exception:
        return {}
    reserved = reserved_received(conn)
    return {int(v["variant_id"]): {"available": max(int(v.get("available", v.get("on_hand", 0))) - reserved.get(int(v["variant_id"]), 0), 0),
                                   "as_of": snap.get("snapshot_date")}
            for v in snap.get("variants", []) if int(v["variant_id"]) in variant_ids}


def build_router(app: FastAPI) -> APIRouter:
    require: Callable[..., Any] = app.state.require_roles
    router = APIRouter()

    def conn_dep(engine: Engine = Depends(get_engine)) -> Iterator[Connection]:
        with engine.begin() as conn:
            yield conn

    def order_role(principal: Any = Depends(require())) -> Any:
        if not ORDER_ROLES & set(principal.roles):           # any one of the roles (the service validator requires all it is given); the gateway records the refusal
            raise HTTPException(403, "auth_forbidden_role")
        return principal

    def fail(exc: SpecialOrderError) -> HTTPException:
        return HTTPException(exc.status, exc.code)

    @router.post("/special-orders", status_code=201)
    def create(body: OrderIn, idempotency_key: str | None = Header(default=None, max_length=80), conn: Connection = Depends(conn_dep),
               principal: Any = Depends(order_role)) -> dict[str, Any]:
        try:
            oid = create_order(conn, principal.subject, [NewLine(ln.qty, ln.sku, ln.description) for ln in body.lines], body.date_needed, idempotency_key)
        except SpecialOrderError as exc:
            raise fail(exc) from exc
        out = order_json(conn, get_order(conn, oid))
        from db.tables import product_refs

        skus = {ln["sku"] for ln in out["lines"] if ln["sku"]}
        by_sku = {r.sku: int(r.variant_id) for r in conn.execute(select(product_refs.c.sku, product_refs.c.variant_id).where(product_refs.c.sku.in_(skus))).all()}
        stock = _stock(app, conn, set(by_sku.values()))
        for ln in out["lines"]:
            ln["stock"] = stock.get(by_sku.get(ln["sku"], -1)) if ln["sku"] else None
        return out

    @router.get("/special-orders/attention")
    def attention_list(conn: Connection = Depends(conn_dep), principal: Any = Depends(order_role)) -> dict[str, Any]:
        if not {"buyer", "admin"} & set(principal.roles):
            raise HTTPException(403, "auth_forbidden_role")
        return {"lines": attention(conn)}

    @router.get("/special-orders/products")
    def products(q: str = Query(min_length=2, max_length=60), conn: Connection = Depends(conn_dep), _p: Any = Depends(order_role)) -> dict[str, Any]:
        """FR-002: find a product by SKU or name while registering; SKU and name only, never the Siweb id."""
        from db.tables import product_refs

        like = f"%{q.strip().lower()}%"
        rows = conn.execute(select(product_refs.c.sku, product_refs.c.name).where(product_refs.c.sku.is_not(None))
                            .where(func.lower(product_refs.c.sku).like(like) | func.lower(product_refs.c.name).like(like))
                            .order_by(product_refs.c.sku).limit(20)).all()
        return {"products": [{"sku": r.sku, "name": r.name} for r in rows]}

    @router.get("/special-orders/products/stock")
    def product_stock(sku: str = Query(min_length=1, max_length=60), conn: Connection = Depends(conn_dep), _p: Any = Depends(order_role)) -> dict[str, Any]:
        """FR-005: the stock of the chosen product and its date, before the order is saved. Null when it cannot be read now."""
        try:
            vid = resolve_sku(conn, sku)
        except SpecialOrderError as exc:
            raise fail(exc) from exc
        return {"sku": sku.strip(), "stock": _stock(app, conn, {vid}).get(vid)}

    @router.get("/special-orders")
    def listing(state: str | None = Query(default=None, pattern="^(pending_link|pending|in_proposal|ordered|received|handed_over|cancelled)$"),
                q: str | None = Query(default=None, max_length=60), page: int | None = Query(default=None, ge=1, le=1_000_000), page_size: int = 50,
                sort: str | None = Query(default=None, max_length=20), order: str | None = Query(default=None, max_length=4), version: str | None = Query(default=None, max_length=40),
                conn: Connection = Depends(conn_dep), _p: Any = Depends(order_role)) -> dict[str, Any]:
        today = datetime.now(UTC).date()
        if page is None:
            return list_orders(conn, today, state, q)
        query = checked(None, sort, order, page, page_size, version)
        return page_orders(conn, today, state, replace(query, q=(q or "").strip() or None))      # one character is enough here, as before the common rules

    def run(fn: Callable[[], Any], conn: Connection, order_id: str) -> dict[str, Any]:
        try:
            fn()
            return order_json(conn, get_order(conn, order_id))
        except SpecialOrderError as exc:
            raise fail(exc) from exc

    @router.post("/special-orders/{order_id}/lines/{line_id}/link")
    def link(order_id: str, line_id: str, body: LinkIn, conn: Connection = Depends(conn_dep), principal: Any = Depends(order_role)) -> dict[str, Any]:
        if not {"buyer", "admin"} & set(principal.roles):          # linking a SKU is a purchasing decision, not a shop task
            raise HTTPException(403, "auth_forbidden_role")
        return run(lambda: link_line(conn, order_id, line_id, body.sku, principal.subject), conn, order_id)

    @router.post("/special-orders/{order_id}/lines/{line_id}/received")
    def received(order_id: str, line_id: str, body: ReceivedIn, conn: Connection = Depends(conn_dep), principal: Any = Depends(order_role)) -> dict[str, Any]:
        return run(lambda: mark_received(conn, order_id, line_id, body.qty, principal.subject), conn, order_id)

    @router.post("/special-orders/{order_id}/lines/{line_id}/handed-over")
    def handed_over(order_id: str, line_id: str, conn: Connection = Depends(conn_dep), principal: Any = Depends(order_role)) -> dict[str, Any]:
        return run(lambda: hand_over(conn, order_id, line_id, principal.subject), conn, order_id)

    @router.post("/special-orders/{order_id}/cancel")
    def cancel_order(order_id: str, body: CancelIn, conn: Connection = Depends(conn_dep), principal: Any = Depends(order_role)) -> dict[str, Any]:
        return run(lambda: cancel(conn, order_id, body.version, principal.subject, body.line_ids, body.confirm), conn, order_id)

    @router.get("/special-orders/{order_id}")
    def read(order_id: str, conn: Connection = Depends(conn_dep), _p: Any = Depends(order_role)) -> dict[str, Any]:
        try:
            return order_json(conn, get_order(conn, order_id))
        except SpecialOrderError as exc:
            raise fail(exc) from exc

    @router.patch("/special-orders/{order_id}")
    def patch(order_id: str, body: OrderPatch, engine: Engine = Depends(get_engine), principal: Any = Depends(order_role)) -> dict[str, Any]:
        try:
            # The name comes from Siweb, never from the browser. Read first: the edit locks the proposals, and Siweb may take seconds (T103).
            found = read_customer(engine, body.customer_ref, principal.subject) if body.customer_ref is not None else None
            with engine.begin() as conn:
                version = edit_order(conn, order_id, principal.subject, body.version, body.quantities, body.date_needed,
                                     clear_date="date_needed" in body.model_fields_set and body.date_needed is None)
                if found is not None and body.customer_ref is not None:
                    customers.link(conn, order_id, version, body.customer_ref, str(found["name"]), principal.subject)
                return order_json(conn, get_order(conn, order_id))
        except SpecialOrderError as exc:
            raise fail(exc) from exc

    def contacts() -> Any:
        return getattr(app.state, "contacts", None)

    def read_customer(engine: Engine, ref: int, actor: str) -> dict[str, Any]:
        """One contact from Siweb; when it is no longer there, its open orders ask for a new link (research R9)."""
        try:
            return customers.detail(contacts(), ref)
        except SpecialOrderError as exc:
            if exc.code == "unknown_customer":
                with engine.begin() as conn:                        # its own transaction: the refusal must not undo it
                    flag_missing_customer(conn, ref, actor)
            raise

    @router.get("/customers/search")
    def customer_search(q: str = Query(min_length=2, max_length=80), _p: Any = Depends(order_role)) -> dict[str, Any]:
        try:
            return {"matches": customers.search(contacts(), q)}
        except SpecialOrderError as exc:
            raise fail(exc) from exc

    @router.get("/customers/status")
    def customer_status(_p: Any = Depends(order_role)) -> dict[str, bool]:
        return {"enabled": contacts() is not None}                  # the screen offers customers only when they can be used

    @router.get("/customers/{ref}")
    def customer_detail(ref: int, engine: Engine = Depends(get_engine), principal: Any = Depends(order_role)) -> dict[str, Any]:
        try:
            return read_customer(engine, ref, principal.subject)    # phone and e-mail for this answer only; never stored
        except SpecialOrderError as exc:
            raise fail(exc) from exc

    @router.post("/customers", status_code=201)
    def customer_create(body: CustomerIn, principal: Any = Depends(order_role)) -> Any:
        try:
            return customers.create(contacts(), body.name, body.phone, body.email, principal.subject, principal.auth_time, body.confirm_no_duplicate)
        except SpecialOrderError as exc:
            if exc.code == "customer_probable_duplicate":
                return JSONResponse(status_code=409, content={"detail": exc.code, "matches": getattr(exc, "matches", [])})
            raise fail(exc) from exc

    def admin(principal: Any = Depends(require())) -> Any:
        if "admin" not in principal.roles:
            raise HTTPException(403, "auth_forbidden_role")
        return principal

    @router.post("/admin/customers/{ref}/erasure")
    def erasure(ref: int, conn: Connection = Depends(conn_dep), principal: Any = Depends(admin)) -> dict[str, Any]:
        return {"blocked_orders": erase_customer(conn, ref, principal.subject)}

    @router.post("/admin/special-orders/{order_id}/customer")
    def blocked_view(order_id: str, body: ReasonIn, conn: Connection = Depends(conn_dep), principal: Any = Depends(admin)) -> dict[str, Any]:
        try:
            return admin_view(conn, order_id, body.reason, principal.subject)
        except SpecialOrderError as exc:
            raise fail(exc) from exc

    return router

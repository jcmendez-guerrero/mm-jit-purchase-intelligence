"""BFF aggregation routes per specs/001-mmi-purchase-intelligence/contracts/bff-api.openapi.yaml (T111)."""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime
from typing import Any, Literal

from auth import entra
from auth.session import (
    SessionData,
    clear_session_cookie,
    create_session,
    get_current_session,
    set_session_cookie,
)
from clients.inventory import InventoryClient
from clients.procurement import ProcurementClient
from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request, Response
from fastapi.responses import RedirectResponse
from mmi_common.paging import PageQuery, optional_page_query, page_query
from pydantic import BaseModel, Field
from routes.admin_roles import has_at_least_two_eligible_approvers
from routes.rbac import require_fresh_mfa, require_roles, require_session
from scrub import without_erp_ids

logger = logging.getLogger("mmi.api_bff.routes")

router = APIRouter()
SKU_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,59}$"      # one rule for every route that takes a SKU: no `..`, no slash (httpx would collapse dot-segments)
RENEWED_PATH = "/segundo-factor"                  # the web page that ends a renewal
EXPORT_ROLES = ("buyer", "approver", "admin")        # FR-010: the roles that may download a proposal or a scenario file

_inventory_client = InventoryClient()
_procurement_client = ProcurementClient()


def get_inventory_client() -> InventoryClient:
    return _inventory_client


def get_procurement_client() -> ProcurementClient:
    return _procurement_client


CODE_FILTER = r"^[a-z0-9_]{1,40}$"                    # the shape of a filter that is a stable code; the owning service knows the allowed ones
ID_FILTER = "^[A-Za-z0-9_-]{1,36}$"


async def fetch_page(client: InventoryClient | ProcurementClient, session: SessionData, path: str, page: PageQuery, **filters: Any) -> Any:
    """One page of a list, searched, filtered and sorted by the service that owns it (feature 023). Products are named by SKU: the ERP ids are taken out."""
    params = {**page.params(), **{k: v for k, v in filters.items() if v is not None}}
    return without_erp_ids(await client.forward("GET", path, params=params, user_id=session.user_id, roles=session.roles))


class DevLoginBody(BaseModel):
    user_id: str = "buyer-1"
    email: str = "buyer1@example.invalid"
    roles: list[str] = Field(default_factory=lambda: ["viewer", "buyer"])


# --- Authentication / Session endpoints ---

def dev_login_enabled() -> bool:
    """Off unless explicitly enabled, and never in production: the endpoint mints a session for a caller-chosen user."""
    return os.environ.get("MMI_ENABLE_DEV_LOGIN") == "1" and os.environ.get("MMI_ENV", "dev") != "prod"


@router.get("/auth/config")
def auth_config() -> dict[str, Any]:
    """Public: which sign-in the login page offers. Development role chooser, Entra ID, or none configured."""
    if dev_login_enabled():
        return {"mode": "dev"}
    return {"mode": "entra" if entra.entra_config() else "none"}


def _login_failed(code: str, renewing: bool = False) -> RedirectResponse:
    resp = RedirectResponse(f"{RENEWED_PATH}?error=1" if renewing else f"/?login_error={code}", status_code=303)
    resp.delete_cookie(entra.STATE_COOKIE, path="/api/auth")
    return resp


@router.get("/auth/login")
def entra_login(renew: bool = False) -> Response:
    """``renew=1``: a signed-in person verifies the second factor again in another tab (feature 022, T100)."""
    cfg = entra.entra_config()
    if cfg is None or dev_login_enabled():
        raise HTTPException(status_code=404, detail="not_found")
    url, cookie = entra.begin(cfg, True) if renew else entra.begin(cfg)
    resp = RedirectResponse(url, status_code=303)
    secure = os.environ.get("MMI_ENV", "dev") == "prod" or os.environ.get("MMI_COOKIE_SECURE", "").lower() in ("1", "true")
    resp.set_cookie(entra.STATE_COOKIE, cookie, max_age=entra.STATE_TTL_SECONDS, httponly=True, samesite="lax", secure=secure, path="/api/auth")
    return resp


@router.get("/auth/callback")
def entra_callback(request: Request, code: str = "", state: str = "", error: str = "") -> Response:
    cfg = entra.entra_config()
    if cfg is None or dev_login_enabled():
        raise HTTPException(status_code=404, detail="not_found")
    current = get_current_session(request)
    renewing = current is not None and entra.is_renewal(request.cookies.get(entra.STATE_COOKIE))      # with the session gone it is an ordinary sign-in
    if error or not code or not state:
        return _login_failed("denied", renewing)
    try:
        user_id, email, token_roles, mfa_time, name = entra.complete(cfg, request.cookies.get(entra.STATE_COOKIE), state, code)
    except entra.EntraError as exc:
        logger.warning("entra sign-in refused: %s", exc.code)
        return _login_failed(exc.code, renewing)
    from routes.admin_roles import get_store

    rec = get_store().get(user_id)                         # the in-app registry wins; otherwise the token's app roles
    if rec is not None and not rec.active:
        return _login_failed("forbidden", renewing)
    roles = list(rec.roles) if rec else (token_roles or ["viewer"])
    session = create_session(user_id=user_id, email=email, roles=roles, mfa_auth_time=mfa_time or datetime(1970, 1, 1, tzinfo=UTC), name=name)
    if renewing and current is not None:
        if user_id != current.user_id or not session.is_mfa_fresh():
            return _login_failed("denied", True)           # another account, or no proof of a new second factor: the open session stays as it was
        session.csrf_token = current.csrf_token            # the page left open in the other tab goes on working
    resp = RedirectResponse(RENEWED_PATH if renewing else "/", status_code=303)
    set_session_cookie(resp, session)
    resp.delete_cookie(entra.STATE_COOKIE, path="/api/auth")
    return resp


@router.post("/auth/dev-login")
def dev_login(body: DevLoginBody, response: Response) -> dict[str, Any]:
    if not dev_login_enabled():
        raise HTTPException(status_code=404, detail="not_found")
    from routes.admin_roles import get_store

    rec = get_store().get(body.user_id)                    # the registry decides roles; the body can never escalate
    if rec is not None and not rec.active:
        raise HTTPException(status_code=403, detail="auth_forbidden_role")
    roles = list(rec.roles) if rec else ["viewer"]
    session = create_session(user_id=body.user_id, email=body.email, roles=roles)
    set_session_cookie(response, session)
    return _me(session)


@router.post("/auth/logout")
def logout(response: Response, session: SessionData = Depends(require_session)) -> dict[str, bool]:
    clear_session_cookie(response)
    return {"ok": True}


@router.get("/me")
def me(session: SessionData = Depends(require_session)) -> dict[str, Any]:
    return _me(session)


def _me(session: SessionData) -> dict[str, Any]:
    """GET /api/me v2 (contracts/me-response.md): `roles` are effective, for showing and hiding; `granted_roles` as assigned."""
    return {
        "user_id": session.user_id,
        "name": session.name,
        "email": session.email,
        "roles": session.effective_roles,
        "granted_roles": list(session.roles),
        "mfa_auth_time": session.mfa_auth_time,
        "csrf_token": session.csrf_token,
    }


# --- Dashboard & Inventory ---

@router.get("/dashboard/risk")
async def get_dashboard_risks(
    warehouse_id: int | None = Query(None),
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: InventoryClient = Depends(get_inventory_client),
) -> list[dict[str, Any]]:
    return await client.get_risks(warehouse_id=warehouse_id, roles=session.roles)


@router.get("/dashboard/risk/page")
async def get_dashboard_risk_page(
    page: PageQuery = Depends(page_query),
    type: str | None = Query(None, pattern=CODE_FILTER),
    severity: str | None = Query(None, pattern=CODE_FILTER),
    warehouse_id: int | None = Query(None, ge=0),
    category: str | None = Query(None, pattern="^(A|B|C|critical)$"),
    family: str | None = Query(None, min_length=1, max_length=120),
    supplier_id: str | None = Query(None, pattern=ID_FILTER),
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: InventoryClient = Depends(get_inventory_client),
) -> Any:
    return await fetch_page(client, session, "/risk/page", page, type=type, severity=severity, warehouse_id=warehouse_id, category=category, family=family, supplier_id=supplier_id)


@router.get("/products/search")
async def search_products(
    q: str = Query(max_length=80),
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: InventoryClient = Depends(get_inventory_client),
) -> Any:
    """At most 20 products by SKU or part of the name, for the command palette (research R11). Same roles as the product page."""
    q = q.strip()
    if not (3 <= len(q) <= 60 and q.isprintable()):
        raise HTTPException(status_code=422, detail="request_invalid")
    return without_erp_ids(await client.forward("GET", "/products/search", params={"q": q}, user_id=session.user_id, roles=session.roles))


@router.get("/inventory/skus/{sku}")
async def get_sku_detail(
    sku: str = Path(pattern=SKU_PATTERN),
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: InventoryClient = Depends(get_inventory_client),
) -> dict[str, Any]:
    return await client.get_sku_detail(sku, roles=session.roles)


@router.get("/data-quality/import-errors")
async def get_import_errors(
    page: PageQuery | None = Depends(optional_page_query),
    reason: str | None = Query(None, pattern=CODE_FILTER),
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: InventoryClient = Depends(get_inventory_client),
) -> dict[str, Any]:
    if page is not None:
        return await fetch_page(client, session, "/review", page, reason=reason)
    return await client.get_review_items(roles=session.roles)


@router.get("/data-quality/sync-issues")
async def get_sync_issues(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    page: PageQuery | None = Depends(optional_page_query),
    kind: str | None = Query(None, pattern=CODE_FILTER),
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: InventoryClient = Depends(get_inventory_client),
) -> dict[str, Any]:
    """Feature 022: catalogue and stock problems found while collecting from the ERP, by SKU. With ``page``, one page (feature 023)."""
    if page is not None:
        return await fetch_page(client, session, "/sync-issues", page, kind=kind)
    return await client.get_sync_issues(limit=limit, offset=offset, roles=session.roles)


class ResolveBody(BaseModel):
    decision: str = Field(..., pattern="^(release|ignore)$")


@router.post("/data-quality/import-errors/{error_id}/resolve", status_code=204)
async def resolve_import_error(
    error_id: int,
    body: ResolveBody,
    session: SessionData = Depends(require_roles("buyer", "admin")),
    client: InventoryClient = Depends(get_inventory_client),
) -> None:
    # Map release -> confirm
    mapped_decision = "confirm" if body.decision == "release" else "ignore"
    await client.decide_review(ids=[error_id], decision=mapped_decision, user_id=session.user_id, roles=session.roles)


# --- Suppliers & Costs ---

@router.get("/suppliers")
async def list_suppliers(
    status: str | None = Query(default=None, pattern="^(active|deactivated)$"),
    classification: str | None = Query(default=None, pattern="^(purchasing|non_purchasing|unclassified)$"),
    q: str | None = Query(default=None, max_length=100),
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> list[dict[str, Any]]:
    params = {k: v for k, v in (("status", status), ("classification", classification), ("q", q)) if v}
    return await client.get_suppliers(roles=session.roles, params=params or None)


@router.get("/suppliers/{supplier_id}/terms")
async def get_supplier_terms(
    supplier_id: str,
    as_of: str | None = Query(default=None),
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> dict[str, Any]:
    return await client.get_supplier_terms(supplier_id, as_of=as_of, roles=session.roles)


@router.put("/suppliers/{supplier_id}/terms")
async def update_supplier_terms(
    supplier_id: str,
    terms: dict[str, Any],
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    session: SessionData = Depends(require_roles("buyer")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> dict[str, Any]:
    return await client.put_supplier_terms(supplier_id=supplier_id, terms=terms, user_id=session.user_id, roles=session.roles, if_match=if_match,
                                           idempotency_key=idempotency_key)


@router.get("/product-suppliers/{sku:path}/{supplier_id}/terms")
async def get_override_terms(
    supplier_id: str,
    sku: str = Path(pattern=SKU_PATTERN),
    as_of: str | None = Query(default=None),
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> dict[str, Any]:
    return await client.get_override_terms(sku, supplier_id, as_of=as_of, roles=session.roles)


@router.put("/product-suppliers/{sku:path}/{supplier_id}/terms")
async def update_override_terms(
    supplier_id: str,
    body: dict[str, Any],
    sku: str = Path(pattern=SKU_PATTERN),
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    session: SessionData = Depends(require_roles("buyer")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> dict[str, Any]:
    return await client.put_override_terms(sku=sku, supplier_id=supplier_id, body=body, user_id=session.user_id, roles=session.roles,
                                           if_match=if_match, idempotency_key=idempotency_key)


@router.get("/costs")
async def list_costs(
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> list[dict[str, Any]]:
    return await client.get_costs(roles=session.roles)


@router.get("/costs/page")
async def list_costs_page(
    page: PageQuery = Depends(page_query),
    supplier_id: str | None = Query(None, pattern=ID_FILTER),
    status: str | None = Query(None, pattern=CODE_FILTER),
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> Any:
    return await fetch_page(client, session, "/costs/page", page, supplier_id=supplier_id, status=status)


@router.post("/costs/import")
async def import_costs(
    payload: dict[str, Any],
    session: SessionData = Depends(require_roles("buyer", "admin")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> dict[str, Any]:
    return await client.import_costs(payload=payload, user_id=session.user_id, roles=session.roles)


@router.get("/cost-writes")
async def list_cost_writes(
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> list[dict[str, Any]]:
    return await client.get_cost_writes(roles=session.roles)


@router.get("/cost-writes/page")
async def list_cost_writes_page(
    page: PageQuery = Depends(page_query),
    status: str | None = Query(None, pattern=CODE_FILTER),
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> Any:
    return await fetch_page(client, session, "/cost-writes/page", page, status=status)


# --- Proposals & Orders ---

@router.get("/proposals")
async def list_proposals(
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> list[dict[str, Any]]:
    return await client.get_proposals(roles=session.roles)


@router.get("/proposals/{proposal_id}")
async def get_proposal(
    proposal_id: str,
    lines: Literal["none"] | None = Query(None, description="none leaves out the lines; totals and supplier groups stay"),
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> dict[str, Any]:
    return await client.get_proposal(proposal_id=proposal_id, roles=session.roles, lines=lines)


@router.get("/proposals/{proposal_id}/lines")
async def list_proposal_lines(
    proposal_id: str = Path(pattern=ID_FILTER),
    page: PageQuery = Depends(page_query),
    supplier_id: str | None = Query(None, pattern=ID_FILTER),
    risk: str | None = Query(None, pattern=CODE_FILTER),
    modified: bool | None = Query(None),
    sku: str | None = Query(None, min_length=1, max_length=60),
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> Any:
    return await fetch_page(client, session, f"/proposals/{proposal_id}/lines", page, supplier_id=supplier_id, risk=risk, modified=modified, sku=sku)


@router.put("/proposals/{proposal_id}/lines/{line_id}")
async def edit_proposal_line(
    proposal_id: str,
    line_id: str,
    payload: dict[str, Any],
    lines: Literal["none"] | None = Query(None),
    if_match: str | None = Header(default=None),
    session: SessionData = Depends(require_roles("buyer")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> dict[str, Any]:
    return await client.edit_proposal_line(proposal_id=proposal_id, line_id=line_id, payload=payload, user_id=session.user_id, roles=session.roles, if_match=if_match, lines=lines)


@router.post("/proposals/{proposal_id}/submit")
async def submit_proposal(
    proposal_id: str,
    if_match: str | None = Header(default=None),
    session: SessionData = Depends(require_roles("buyer")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> dict[str, Any]:
    if not has_at_least_two_eligible_approvers():            # FR-002: separation of duties needs two people who could approve
        raise HTTPException(status_code=409, detail="approval_fewer_than_two_approvers")
    return await client.submit_proposal(proposal_id=proposal_id, user_id=session.user_id, roles=session.roles, if_match=if_match)


@router.post("/proposals/{proposal_id}/approve", dependencies=[Depends(require_fresh_mfa())])
async def approve_proposal(
    proposal_id: str,
    if_match: str | None = Header(default=None),
    session: SessionData = Depends(require_roles("approver")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> dict[str, Any]:
    return await client.approve_proposal(proposal_id=proposal_id, user_id=session.user_id, roles=session.roles, if_match=if_match)


@router.get("/proposals/{proposal_id}/export")
async def export_proposal(
    proposal_id: str,
    format: str = Query("csv", pattern="^(csv|xlsx)$"),
    supplier_id: str | None = Query(None),
    session: SessionData = Depends(require_roles(*EXPORT_ROLES)),     # FR-010: a viewer cannot export (the refusal is logged by require_roles)
    client: ProcurementClient = Depends(get_procurement_client),
) -> Response:
    content = await client.export_proposal(proposal_id=proposal_id, fmt=format, supplier_id=supplier_id, roles=session.roles)
    media_type = "text/csv; charset=utf-8" if format == "csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    filename = f"propuesta_{proposal_id[:8]}.{format}"
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/proposals/{proposal_id}/orders/{supplier_id}/confirm", status_code=201)
async def confirm_order(
    proposal_id: str,
    supplier_id: str,
    payload: dict[str, Any],
    session: SessionData = Depends(require_roles("buyer", "admin")),
    client: ProcurementClient = Depends(get_procurement_client),
) -> dict[str, Any]:
    return await client.confirm_order(proposal_id=proposal_id, supplier_id=supplier_id, payload=payload, user_id=session.user_id, roles=session.roles)


# --- Configuration ---

@router.get("/config/service-levels")
async def get_service_levels(
    session: SessionData = Depends(require_roles("viewer", "buyer", "approver", "admin")),
    client: InventoryClient = Depends(get_inventory_client),
) -> dict[str, Any]:
    return await client.get_service_levels(roles=session.roles)


class LossCutoverPutBody(BaseModel):
    effective_date: str


@router.put("/config/loss-cutover")
def put_loss_cutover(
    body: LossCutoverPutBody,
    session: SessionData = Depends(require_roles("admin")),
) -> dict[str, Any]:
    return {"effective_date": body.effective_date, "updated_by": session.user_id}

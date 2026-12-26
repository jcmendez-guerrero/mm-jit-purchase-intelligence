"""T145: scenario routes. Buyers create and promote; everyone signed in can read and export. The BFF forwards the user and the Idempotency-Key."""

from __future__ import annotations

from typing import Any, Literal

from auth.session import SessionData
from clients.procurement import ProcurementClient
from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Response
from mmi_common.paging import PageQuery, page_query
from routes.api import EXPORT_ROLES, ID_FILTER, fetch_page, get_procurement_client
from routes.rbac import require_roles

router = APIRouter(prefix="/scenarios")
READ = ("viewer", "buyer", "approver", "admin")


def _without_ids(body: Any) -> Any:
    """Rule 5: people see SKUs; the browser never receives the ERP ids of the critical products (procurement sends both)."""
    infeasible = body.get("summary", {}).get("infeasible") if isinstance(body, dict) and isinstance(body.get("summary"), dict) else None
    if isinstance(infeasible, dict):
        infeasible.pop("clinical_critical_variants", None)
    return body


@router.post("", status_code=201)
async def create(body: dict[str, Any], idempotency_key: str | None = Header(default=None), session: SessionData = Depends(require_roles("buyer")),
                 proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    if not idempotency_key:
        raise HTTPException(status_code=422, detail="idempotency_key_required")
    return _without_ids(await proc.forward("POST", "/scenarios", json=body, user_id=session.user_id, roles=session.roles, extra_headers={"Idempotency-Key": idempotency_key}))


@router.get("")
async def listing(session: SessionData = Depends(require_roles(*READ)), proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("GET", "/scenarios", user_id=session.user_id, roles=session.roles)


@router.get("/{sid}")
async def read(sid: str, lines: Literal["none"] | None = Query(None, description="none leaves out the lines; totals stay"), session: SessionData = Depends(require_roles(*READ)),
               proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return _without_ids(await proc.forward("GET", f"/scenarios/{sid}", params={"lines": lines} if lines else None, user_id=session.user_id, roles=session.roles))


@router.get("/{sid}/lines")
async def lines_page(sid: str = Path(pattern=ID_FILTER), page: PageQuery = Depends(page_query), supplier_id: str | None = Query(None, pattern=ID_FILTER),
                     session: SessionData = Depends(require_roles(*READ)), proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await fetch_page(proc, session, f"/scenarios/{sid}/lines", page, supplier_id=supplier_id)


@router.post("/{sid}/promote", status_code=201)
async def promote(sid: str, body: dict[str, Any] | None = None, session: SessionData = Depends(require_roles("buyer")),
                  proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("POST", f"/scenarios/{sid}/promote", json=body or {}, user_id=session.user_id, roles=session.roles)


@router.get("/{sid}/export")
async def export(sid: str, format: str = Query(pattern="^(csv|xlsx)$"), session: SessionData = Depends(require_roles(*EXPORT_ROLES)),
                 proc: ProcurementClient = Depends(get_procurement_client)) -> Response:
    res = await proc.forward_raw("GET", f"/scenarios/{sid}/export", params={"format": format}, user_id=session.user_id, roles=session.roles)
    return Response(res.content, media_type=res.headers.get("content-type"), headers={k: v for k, v in res.headers.items() if k.lower() == "content-disposition"})

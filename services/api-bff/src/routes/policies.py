"""T087 / T091 / T095: the policy console. Three independently revisioned sections, composed here and owned by their services:

* purchasing  (procurement-service): service levels, safety stock, min/max, cadence, budget caps, stocking settings, override requests
* demand      (inventory-service): demand exclusions, censoring rules, clinical criticality, category history
* forecast    (forecast-service): approved model parameters

The BFF checks roles and forwards the signed-in user with the revision the editor read (If-Match); it holds no business rule.
"""

from __future__ import annotations

import asyncio
import hashlib
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

import httpx
from auth.session import SessionData
from clients.forecast import ForecastClient
from clients.inventory import InventoryClient
from clients.procurement import ProcurementClient
from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request
from mmi_common.paging import PAGE_SIZES
from routes.api import SKU_PATTERN, get_inventory_client, get_procurement_client
from routes.rbac import log_refusal, require_roles
from scrub import without_variant_ids

router = APIRouter()
_forecast = ForecastClient()
ANY = ("viewer", "buyer", "approver", "admin")
POLICY_PATHS = ("/api/policies", "/api/budget-caps", "/api/stocking", "/api/policy-overrides", "/api/demand-rules", "/api/parameters", "/api/products/")


AUDIT_SOURCE_LIMIT = 5000          # the most rows a service returns: older ones are reached with a narrower date range (research R10)
MADRID = ZoneInfo("Europe/Madrid")
AUDIT_SCOPES = {"policy": ("policy.",), "budget": ("budget_cap.",), "safety_stock": ("stocking.", "policy_override."),
                "demand": ("demand_exclusion.", "censoring_rule.", "criticality."), "forecast": ("parameter.",), "access": ("access.",)}


def _madrid_day(at: str) -> date:
    """The calendar day a stored UTC instant falls on for the people reading the audit (es-ES, rule 8)."""
    d = datetime.fromisoformat(at)
    return (d if d.tzinfo else d.replace(tzinfo=UTC)).astimezone(MADRID).date()


def _day_start_utc(day: date) -> str:
    return datetime.combine(day, time.min, MADRID).astimezone(UTC).isoformat()


async def _audit_source(client: Any, session: SessionData, params: dict[str, Any], limit: int) -> tuple[list[dict[str, Any]], int]:
    """The newest ``limit`` rows of one service and how many it holds."""
    got = await client.forward("GET", "/policy-audit", params={"limit": limit, **params}, user_id=session.user_id, roles=session.roles)
    items = got.get("items", [])
    return items, got.get("total", len(items))


def _need_fresh_mfa(request: Request, session: SessionData) -> None:
    """Budget caps and global-scope values move money or stock rules for the whole business: they need a second factor from the last 5 minutes (feature 011 FR-012)."""
    if not session.is_mfa_fresh(max_age_seconds=300):
        log_refusal(request, session.user_id, session.roles, [], "forbidden_mfa_stale")
        raise HTTPException(status_code=403, detail="auth_mfa_stale")


def get_forecast_client() -> ForecastClient:
    return _forecast


async def _section(call: Any) -> dict[str, Any]:
    """One section failing must not hide the others: the console shows which part is unavailable."""
    try:
        return {"ok": True, "data": await call}
    except httpx.HTTPStatusError as exc:
        return {"ok": False, "error": "downstream_refused" if 400 <= exc.response.status_code < 500 else "downstream_unavailable"}
    except (httpx.TransportError, RuntimeError):
        return {"ok": False, "error": "downstream_unavailable"}


@router.get("/policy-console")
async def policy_console(
    section: Literal["purchasing", "demand", "forecast"] | None = Query(None, description="only this section, asking only its service"),
    session: SessionData = Depends(require_roles("viewer")),
    proc: ProcurementClient = Depends(get_procurement_client),
    inv: InventoryClient = Depends(get_inventory_client),
    fc: ForecastClient = Depends(get_forecast_client),
) -> dict[str, Any]:
    r, u = session.roles, session.user_id
    out: dict[str, Any] = {}
    if section in (None, "purchasing"):
        purchasing = await _section(proc.forward("GET", "/policies", user_id=u, roles=r))
        if purchasing.get("ok") and isinstance(purchasing["data"], dict):
            purchasing["data"]["policies"] = without_variant_ids(purchasing["data"].get("policies", []))
        out["purchasing"] = purchasing
    if section in (None, "demand"):
        out["demand"] = await _section(inv.forward("GET", "/demand-rules", user_id=u, roles=r))
    if section in (None, "forecast"):
        out["forecast"] = await _section(fc.forward("GET", "/parameters", user_id=u, roles=r))
    return out


# ---- purchasing -----------------------------------------------------------------------------------------------------------------

@router.get("/policies/{scope}/{key}")
async def get_policy(scope: str, key: str, session: SessionData = Depends(require_roles("viewer")), proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return await proc.forward("GET", f"/policies/{scope}/{key}", user_id=session.user_id, roles=session.roles)


@router.put("/policies/{scope}/{key}")
async def put_policy(request: Request, scope: str, key: str, body: dict[str, Any], if_match: str | None = Header(default=None),
                     session: SessionData = Depends(require_roles("buyer")), proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    if scope == "global":
        _need_fresh_mfa(request, session)                       # the role is checked first, like the cost operations
    return await proc.forward("PUT", f"/policies/{scope}/{key}", json=body, user_id=session.user_id, roles=session.roles, if_match=if_match)


@router.delete("/policies/{scope}/{key}")
async def clear_policy(request: Request, scope: str, key: str, if_match: str | None = Header(default=None), session: SessionData = Depends(require_roles("buyer")),
                       proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    """Removes an override (a new revision with every field empty); global scope needs the same fresh second factor as saving it."""
    if scope == "global":
        _need_fresh_mfa(request, session)
    return await proc.forward("DELETE", f"/policies/{scope}/{key}", user_id=session.user_id, roles=session.roles, if_match=if_match)


@router.post("/policies/{scope}/{key}/preview")
async def preview_policy(scope: str, key: str, body: dict[str, Any], session: SessionData = Depends(require_roles("buyer")),
                         proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    out = await proc.forward("POST", f"/policies/{scope}/{key}/preview", json=body, user_id=session.user_id, roles=session.roles)
    if isinstance(out, dict) and "affected" in out:
        out["affected"] = without_variant_ids(out["affected"])
    return out


@router.put("/budget-caps")
async def put_budget(request: Request, body: dict[str, Any], if_match: str | None = Header(default=None), session: SessionData = Depends(require_roles("buyer")),
                     proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    _need_fresh_mfa(request, session)
    return await proc.forward("PUT", "/budget-caps", json=body, user_id=session.user_id, roles=session.roles, if_match=if_match)


@router.get("/products/{sku}/effective-policy")
async def effective_policy(session: SessionData = Depends(require_roles("viewer")), proc: ProcurementClient = Depends(get_procurement_client),
                           inv: InventoryClient = Depends(get_inventory_client), sku: str = Path(pattern=SKU_PATTERN)) -> Any:
    """Each rule with the value in force and where it comes from; the product's segments come from inventory, the values from procurement."""
    seg = await inv.forward("GET", f"/products/{sku}/segments", user_id=session.user_id, roles=session.roles)
    return await proc.forward("GET", f"/products/{sku}/effective-policy", params={"segments": ",".join(seg.get("segments", []))}, user_id=session.user_id, roles=session.roles)


@router.get("/policy-audit")
async def policy_audit(
    session: SessionData = Depends(require_roles("admin")), proc: ProcurementClient = Depends(get_procurement_client),
    inv: InventoryClient = Depends(get_inventory_client), fc: ForecastClient = Depends(get_forecast_client),
    scope: str | None = Query(default=None, pattern="^(policy|budget|safety_stock|demand|forecast|access)$"),
    outcome: str | None = Query(default=None, pattern="^(accepted|refused)$"),
    from_day: date | None = Query(default=None, alias="from"), to_day: date | None = Query(default=None, alias="to"), page: int = Query(default=1, ge=1, le=1000),
    page_size: int = 50, version: str | None = Query(default=None, max_length=40),
) -> dict[str, Any]:
    """Who changed which rule, and who was refused: accepted changes from the services that own the rules, refusals from the gateway's own audit.

    Filtered by what was changed (scope), the outcome and a date range, newest first. Each source gives its newest rows up to the page asked for, so the merged
    page is exact; ``reachable`` is the last page that can be opened, because a source returns at most ``AUDIT_SOURCE_LIMIT`` rows (feature 023, research R10).
    """
    from routes.admin_roles import get_store

    if page_size not in PAGE_SIZES:
        raise HTTPException(422, "request_invalid")
    prefixes = AUDIT_SCOPES.get(scope or "", ())
    since, until = _day_start_utc(from_day) if from_day else None, _day_start_utc(to_day + timedelta(days=1)) if to_day else None
    # The services apply the filters before their row limit, so an old match is never cut by newer rows of another kind.
    params: dict[str, Any] = {**({"prefix": ",".join(prefixes)} if prefixes else {}), **({"outcome": outcome} if outcome else {}),
                              **({"since": since} if since else {}), **({"until": until} if until else {})}
    need = min(page * page_size, AUDIT_SOURCE_LIMIT)
    sources = {"procurement": proc, "inventory": inv, "forecast": fc}

    def keep(i: dict[str, Any]) -> bool:
        return ((not prefixes or i["action"].startswith(prefixes)) and (outcome is None or i.get("outcome") == outcome)
                and (from_day is None or _madrid_day(i["at"]) >= from_day) and (to_day is None or _madrid_day(i["at"]) <= to_day))

    async def read(filters: dict[str, Any], limit: int) -> list[Any]:
        return await asyncio.gather(*(_audit_source(c, session, filters, limit) for c in sources.values()), return_exceptions=True)

    items: list[dict[str, Any]] = []
    unavailable: list[str] = []
    truncated: list[str] = []
    total = 0
    for name, got in zip(sources, await read(params, need), strict=True):
        if isinstance(got, httpx.HTTPError | RuntimeError):
            unavailable.append(name)
            continue
        if isinstance(got, BaseException):
            raise got
        rows, held = got
        kept = [i for i in rows if keep(i)]
        items += kept
        total += held - (len(rows) - len(kept))
        if held > AUDIT_SOURCE_LIMIT:
            truncated.append(name)
    refused, refusals = ([], 0) if outcome == "accepted" or (prefixes and "access." not in prefixes) else get_store().refusals(
        POLICY_PATHS, need, since and datetime.fromisoformat(since), until and datetime.fromisoformat(until))
    items += [{"at": e["ts"], "actor": e["actor"], "action": e["action"], "entity": "access", "entity_id": e["entity_id"], "outcome": "refused",
               **({"reason_code": e["reason_code"]} if e["reason_code"] else {})} for e in refused]
    total += refusals
    total_all = total
    if params:                                                  # "x of y": the same sources without the filters, only for their count
        total_all = get_store().refusals(POLICY_PATHS, 1)[1] + sum(got[1] for got in await read({}, 1) if not isinstance(got, BaseException))
    items.sort(key=lambda i: i["at"], reverse=True)
    last = max(1, -(-total // page_size))
    reachable = min(last, AUDIT_SOURCE_LIMIT // page_size) if truncated or refusals > AUDIT_SOURCE_LIMIT else last
    page = min(page, reachable)
    start = (page - 1) * page_size
    now = hashlib.sha256(f"{total}|{items[0]['at'] if items else ''}|{unavailable}".encode()).hexdigest()[:16]     # an append-only history changes only by growing
    return {"items": items[start:start + page_size], "total": total, "page": page, "page_size": page_size, "unavailable": unavailable, "truncated": truncated, "reachable": reachable,
            "page_info": {"total": total, "total_all": total_all, "page": page, "page_size": page_size, "sort": "time", "order": "desc", "version": now,
                          "changed": version is not None and version != now}}


# Stocking, override and recommendation routes take the SKU (feature 011, FR-018): the ERP variant id is resolved inside procurement and never shown.

@router.get("/stocking/{sku}")
async def get_stocking(session: SessionData = Depends(require_roles("viewer")), proc: ProcurementClient = Depends(get_procurement_client), sku: str = Path(pattern=SKU_PATTERN)) -> Any:
    return without_variant_ids(await proc.forward("GET", f"/stocking/{sku}", user_id=session.user_id, roles=session.roles))


@router.put("/stocking/{sku}")
async def put_stocking(body: dict[str, Any], if_match: str | None = Header(default=None), session: SessionData = Depends(require_roles("buyer")),
                       proc: ProcurementClient = Depends(get_procurement_client), sku: str = Path(pattern=SKU_PATTERN)) -> Any:
    return await proc.forward("PUT", f"/stocking/{sku}", json=body, user_id=session.user_id, roles=session.roles, if_match=if_match)


@router.get("/policy-overrides")
async def list_overrides(status: str = "pending", session: SessionData = Depends(require_roles("viewer")), proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return without_variant_ids(await proc.forward("GET", "/policy-overrides", params={"status": status}, user_id=session.user_id, roles=session.roles))


@router.get("/policy-overrides/recommendation/{sku}")
async def recommendation(session: SessionData = Depends(require_roles("viewer")), proc: ProcurementClient = Depends(get_procurement_client), sku: str = Path(pattern=SKU_PATTERN)) -> Any:
    return without_variant_ids(await proc.forward("GET", f"/policy-overrides/recommendation/{sku}", user_id=session.user_id, roles=session.roles))


@router.post("/policy-overrides", status_code=201)
async def create_override(body: dict[str, Any], session: SessionData = Depends(require_roles("buyer")), proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return without_variant_ids(await proc.forward("POST", "/policy-overrides", json=body, user_id=session.user_id, roles=session.roles))


@router.post("/policy-overrides/{rid}/approve")
async def approve_override(rid: str, session: SessionData = Depends(require_roles("approver")), proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return without_variant_ids(await proc.forward("POST", f"/policy-overrides/{rid}/approve", json={}, user_id=session.user_id, roles=session.roles))


@router.post("/policy-overrides/{rid}/reject")
async def reject_override(rid: str, session: SessionData = Depends(require_roles("approver")), proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return without_variant_ids(await proc.forward("POST", f"/policy-overrides/{rid}/reject", json={}, user_id=session.user_id, roles=session.roles))


@router.post("/policy-overrides/{rid}/revert")
async def revert_override(rid: str, session: SessionData = Depends(require_roles("buyer", "approver")), proc: ProcurementClient = Depends(get_procurement_client)) -> Any:
    return without_variant_ids(await proc.forward("POST", f"/policy-overrides/{rid}/revert", json={}, user_id=session.user_id, roles=session.roles))


# ---- demand rules, criticality, category history (inventory) --------------------------------------------------------------------

@router.get("/criticality")
async def criticality(session: SessionData = Depends(require_roles("viewer")), inv: InventoryClient = Depends(get_inventory_client)) -> Any:
    return await inv.forward("GET", "/criticality", user_id=session.user_id, roles=session.roles)


@router.put("/products/{sku}/criticality")
async def set_criticality(body: dict[str, Any], session: SessionData = Depends(require_roles("buyer")), inv: InventoryClient = Depends(get_inventory_client), sku: str = Path(pattern=SKU_PATTERN)) -> Any:
    return await inv.forward("PUT", f"/products/{sku}/criticality", json=body, user_id=session.user_id, roles=session.roles)


@router.post("/demand-rules/exclusions", status_code=201)
async def add_exclusion(body: dict[str, Any], session: SessionData = Depends(require_roles("buyer")), inv: InventoryClient = Depends(get_inventory_client)) -> Any:
    return await inv.forward("POST", "/demand-rules/exclusions", json=body, user_id=session.user_id, roles=session.roles)


@router.put("/demand-rules/exclusions/{xid}")
async def toggle_exclusion(xid: int, body: dict[str, Any], if_match: str | None = Header(default=None), session: SessionData = Depends(require_roles("buyer")),
                           inv: InventoryClient = Depends(get_inventory_client)) -> Any:
    return await inv.forward("PUT", f"/demand-rules/exclusions/{xid}", json=body, user_id=session.user_id, roles=session.roles, if_match=if_match)


@router.put("/demand-rules/rules/{rule}")
async def put_rule(request: Request, rule: str, body: dict[str, Any], if_match: str | None = Header(default=None), session: SessionData = Depends(require_roles("buyer")),
                   inv: InventoryClient = Depends(get_inventory_client)) -> Any:
    _need_fresh_mfa(request, session)                          # a censoring rule changes the forecast inputs of many products (owner decision, T063)
    return await inv.forward("PUT", f"/demand-rules/rules/{rule}", json=body, user_id=session.user_id, roles=session.roles, if_match=if_match)


@router.get("/products/{sku}/segment-history")
async def segment_history_by_sku(session: SessionData = Depends(require_roles("viewer")), inv: InventoryClient = Depends(get_inventory_client), sku: str = Path(pattern=SKU_PATTERN)) -> Any:
    return await inv.forward("GET", f"/products/{sku}/segment-history", user_id=session.user_id, roles=session.roles)


# ---- forecast parameters ---------------------------------------------------------------------------------------------------------

@router.put("/parameters/{key}")
async def put_parameter(request: Request, key: str, body: dict[str, Any], if_match: str | None = Header(default=None), session: SessionData = Depends(require_roles("buyer")),
                        fc: ForecastClient = Depends(get_forecast_client)) -> Any:
    _need_fresh_mfa(request, session)                          # forecast parameters change every forecast (owner decision, T063)
    return await fc.forward("PUT", f"/parameters/{key}", json=body, user_id=session.user_id, roles=session.roles, if_match=if_match)


@router.post("/forecast/runs", status_code=202)
async def request_forecast(session: SessionData = Depends(require_roles("buyer")), fc: ForecastClient = Depends(get_forecast_client)) -> Any:
    return await fc.forward("POST", "/runs", json={}, user_id=session.user_id, roles=session.roles)

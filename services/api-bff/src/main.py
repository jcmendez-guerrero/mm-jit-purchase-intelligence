"""api-bff service entrypoint (T109, T110, T111, T137)."""

import json
import re

import httpx
from auth.identity import current_identity
from auth.session import get_current_session
from clients.base import signer_ready
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from mmi_common.service import create_service_app
from routes.admin_audit import router as admin_audit_router
from routes.admin_ops import router as admin_ops_router
from routes.admin_roles import router as admin_roles_router
from routes.admin_status import router as admin_status_router
from routes.api import router as api_router
from routes.costs import router as costs_router
from routes.dashboard import router as dashboard_router
from routes.data_status import router as data_status_router
from routes.imports import router as imports_router
from routes.local_load import enabled as local_load_enabled
from routes.local_load import router as local_load_router
from routes.policies import router as policies_router
from routes.quality import forecast_router as quality_forecast_router
from routes.quality import router as quality_router
from routes.scenarios import router as scenarios_router
from routes.special_orders import customers_router as special_orders_customers_router
from routes.special_orders import router as special_orders_router
from routes.suppliers import router as suppliers_router
from scrub import without_variant_ids

# In api-bff, user session cookies are used for the frontend API.
# Service skeleton provides /healthz, /readyz.
app: FastAPI = create_service_app("api-bff", validator=lambda: None, readiness=[signer_ready], user_issuer_check=False)



@app.middleware("http")
async def bind_identity(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Make the verified session visible to the downstream clients for the duration of this request only."""
    token = current_identity.set(get_current_session(request))
    try:
        return await call_next(request)
    finally:
        current_identity.reset(token)


@app.middleware("http")
async def keep_variant_ids_off_the_browser(request: Request, call_next):  # type: ignore[no-untyped-def]
    """FR-008a: no JSON answer of the gateway carries `variant_id`; files (CSV, XLSX) and streams pass through untouched."""
    response = await call_next(request)
    if not request.url.path.startswith("/api/") or not response.headers.get("content-type", "").startswith("application/json"):
        return response
    body = b"".join([chunk async for chunk in response.body_iterator])
    try:
        clean = json.dumps(without_variant_ids(json.loads(body)), ensure_ascii=False, separators=(",", ":")).encode()
    except ValueError:
        clean = body
    out = Response(clean, status_code=response.status_code, media_type="application/json")
    out.raw_headers.extend((k, v) for k, v in response.raw_headers if k.lower() not in (b"content-length", b"content-type"))   # a dict would keep one Set-Cookie
    return out


CODE = re.compile(r"[a-z][a-z0-9_:]{0,79}")


def _customer_match(x: object) -> dict[str, object] | None:
    """Only the customer_match.v1 fields pass, with their types; anything else from downstream is dropped."""
    if not isinstance(x, dict) or not isinstance(x.get("customer_ref"), int) or not isinstance(x.get("name"), str):
        return None
    masked = {k: x.get(k) if isinstance(x.get(k), str) and len(str(x.get(k))) <= 130 else None for k in ("phone_masked", "email_masked")}
    return {"customer_ref": x["customer_ref"], "name": str(x["name"])[:120], **masked}


@app.exception_handler(httpx.HTTPStatusError)
async def downstream_status(_: Request, exc: httpx.HTTPStatusError) -> JSONResponse:
    """A downstream refusal keeps its status and its stable code; anything that is not a plain code is replaced, never echoed."""
    status = exc.response.status_code
    if 400 <= status < 500:
        try:
            detail = exc.response.json().get("detail")
        except Exception:
            detail = None
        if status == 422 and isinstance(detail, list):
            detail = "request_invalid"                      # the service's own check of the query or body shape
        body: dict[str, object] = {"detail": detail if isinstance(detail, str) and CODE.fullmatch(detail) else "downstream_refused"}
        if body["detail"] != "downstream_refused":
            try:
                extra = exc.response.json()
            except Exception:
                extra = {}
            if isinstance(extra.get("field"), str) and re.fullmatch(r"[a-z][a-z0-9_]{0,40}", extra["field"]):
                body["field"] = extra["field"]
            if isinstance(extra.get("duplicates"), list) and all(isinstance(d, str) and re.fullmatch(r"[A-Za-z0-9-]{1,64}", d) for d in extra["duplicates"]):
                body["duplicates"] = extra["duplicates"][:20]
            if isinstance(extra.get("open_lines"), int) and not isinstance(extra["open_lines"], bool):
                body["open_lines"] = extra["open_lines"]
            if isinstance(extra.get("running_job_id"), str) and re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", extra["running_job_id"]):
                body["running_job_id"] = extra["running_job_id"]            # feature 018: the backtest that is already running
            if body["detail"] == "customer_probable_duplicate" and isinstance(extra.get("matches"), list):
                body["matches"] = [m for m in (_customer_match(x) for x in extra["matches"][:20]) if m]    # feature 022: masked, never full contact data
        try:
            current = exc.response.json().get("current_version")
        except Exception:
            current = None
        if status == 412 and isinstance(current, int) and not isinstance(current, bool):
            body["current_version"] = current              # a stale editor learns which version is in force
        return JSONResponse(body, status_code=status)
    if status == 503 and exc.response.headers.get("content-type", "").startswith("application/json") and exc.response.text.replace(" ", "") == '{"detail":"customers_unavailable"}':
        return JSONResponse({"detail": "customers_unavailable"}, status_code=503)      # feature 022: only the customer lookup is out; the order can be saved without one
    return JSONResponse({"detail": "downstream_unavailable"}, status_code=502)


@app.exception_handler(httpx.TransportError)
async def downstream_unreachable(_: Request, exc: httpx.TransportError) -> JSONResponse:
    return JSONResponse({"detail": "downstream_unavailable"}, status_code=502)


@app.exception_handler(RuntimeError)
async def identity_unavailable(_: Request, exc: RuntimeError) -> JSONResponse:
    if "identity" in str(exc):
        return JSONResponse({"detail": "authentication_unavailable"}, status_code=503)
    raise exc


# Mount frontend-facing endpoints under /api per bff-api.openapi.yaml
app.include_router(suppliers_router, prefix="/api")
app.include_router(api_router, prefix="/api")
app.include_router(costs_router, prefix="/api")
app.include_router(policies_router, prefix="/api")
app.include_router(imports_router, prefix="/api")
app.include_router(dashboard_router, prefix="/api")
app.include_router(data_status_router, prefix="/api")
app.include_router(scenarios_router, prefix="/api")
app.include_router(special_orders_router, prefix="/api")
app.include_router(special_orders_customers_router, prefix="/api")
app.include_router(admin_status_router, prefix="/api")
app.include_router(admin_roles_router, prefix="/api")
app.include_router(admin_audit_router, prefix="/api")
app.include_router(quality_router, prefix="/api")
app.include_router(quality_forecast_router, prefix="/api")
app.include_router(admin_ops_router, prefix="/api")
if local_load_enabled():          # local export loader only (MMI_LOCAL_LOADER=1, never prod/staging): absent from every cloud configuration
    app.include_router(local_load_router, prefix="/api")

"""PROVISIONAL synthetic contact endpoints (feature 022, T047). The real Siweb paths and shapes are a Gate 0 item (research R12, T040):
these exist only so the contacts module can be tested, and are replaced by the confirmed paths once they are recorded."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter()
SEED: list[dict[str, Any]] = [         # synthetic people and companies only
    {"id": 501, "name": "Ana Sintética", "phone": "600000001", "email": "ana@example.invalid", "type": "customer"},
    {"id": 502, "name": "Bruno Ficticio", "phone": "600000002", "email": None, "type": "customer"},
    {"id": 503, "name": "Proveedor Sintético SL", "phone": "910000003", "email": "pedidos@example.invalid", "type": "supplier"},
]


def _state(request: Request) -> Any:
    return request.app.state.mock


@router.get("/api/public/contacts")
def search(request: Request, q: str = ""):
    s, needle = _state(request), q.strip().lower()
    if s.config.fail_next_contacts:
        s.config.fail_next_contacts -= 1
        return JSONResponse({"success": False, "error": "unavailable"}, status_code=503)
    rows = [c for c in s.contacts if needle and any(needle in str(c.get(k) or "").lower() for k in ("name", "phone", "email"))]
    return {"success": True, "data": rows}


@router.get("/api/public/contacts/{cid}")
def detail(cid: int, request: Request):
    row = next((c for c in _state(request).contacts if c["id"] == cid), None)
    return {"success": True, "data": row} if row else JSONResponse({"success": False, "error": "not found"}, status_code=404)


@router.post("/api/public/contacts")
async def create(request: Request):
    s, body = _state(request), await request.json()
    row = {"id": max((c["id"] for c in s.contacts), default=500) + 1, "name": body.get("name"), "phone": body.get("phone"), "email": body.get("email"),
           "type": body.get("type", "customer")}
    s.contacts.append(row)
    if s.config.timeout_after_create:                      # the contact is created but the answer is lost, as after a timeout
        s.config.timeout_after_create = False
        return JSONResponse({"success": False, "error": "gateway timeout"}, status_code=504)
    return JSONResponse({"success": True, "data": row}, status_code=201)

"""Client for procurement-service."""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import quote

from fastapi import HTTPException

from .base import DownstreamClient


def _save_headers(if_match: str | None, idempotency_key: str | None) -> dict[str, str] | None:
    """The precondition and the retry key, passed through unchanged; None when the caller sent neither."""
    headers = {**({"If-Match": if_match} if if_match else {}), **({"Idempotency-Key": idempotency_key} if idempotency_key else {})}
    return headers or None


def _segment(value: str) -> str:
    """One path segment for a SKU or a supplier id. Slashes are encoded, but `.` and `..` would be collapsed by the HTTP client into another route (T106, T108)."""
    if value in (".", ".."):
        raise HTTPException(status_code=422, detail="request_invalid")
    return quote(value, safe="")


class ProcurementClient(DownstreamClient):
    def __init__(self, base_url: str | None = None):
        url = base_url or os.environ.get("MMI_PROCUREMENT_URL", "http://procurement-service:8000")
        super().__init__(url, "api://mmi-procurement-service")

    async def get_suppliers(self, roles: list[str] | None = None, params: dict[str, str] | None = None) -> list[dict[str, Any]]:
        res = await self.get("/suppliers", params=params, roles=roles)
        res.raise_for_status()
        return res.json()

    async def put_supplier_terms(self, supplier_id: str, terms: dict[str, Any], user_id: str, roles: list[str] | None = None,
                                 if_match: str | None = None, idempotency_key: str | None = None) -> dict[str, Any]:
        res = await self.put(f"/suppliers/{quote(supplier_id, safe='')}/terms", json=terms, user_id=user_id, roles=roles,
                             extra_headers=_save_headers(if_match, idempotency_key))
        res.raise_for_status()
        return res.json()

    async def get_supplier_terms(self, supplier_id: str, as_of: str | None = None, roles: list[str] | None = None) -> dict[str, Any]:
        res = await self.get(f"/suppliers/{quote(supplier_id, safe='')}/terms", params={"as_of": as_of} if as_of else None, roles=roles)
        res.raise_for_status()
        return res.json()

    async def get_override_terms(self, sku: str, supplier_id: str, as_of: str | None = None, roles: list[str] | None = None) -> dict[str, Any]:
        res = await self.get(f"/product-suppliers/{_segment(sku)}/{_segment(supplier_id)}/terms", params={"as_of": as_of} if as_of else None, roles=roles)
        res.raise_for_status()
        return res.json()

    async def put_override_terms(self, sku: str, supplier_id: str, body: dict[str, Any], user_id: str, roles: list[str] | None = None,
                                 if_match: str | None = None, idempotency_key: str | None = None) -> dict[str, Any]:
        res = await self.put(f"/product-suppliers/{_segment(sku)}/{_segment(supplier_id)}/terms", json=body, user_id=user_id, roles=roles,
                             extra_headers=_save_headers(if_match, idempotency_key))
        res.raise_for_status()
        return res.json()

    async def get_costs(self, roles: list[str] | None = None) -> list[dict[str, Any]]:
        res = await self.get("/costs", roles=roles)
        res.raise_for_status()
        return res.json()

    async def import_costs(self, payload: dict[str, Any], user_id: str, roles: list[str] | None = None) -> dict[str, Any]:
        res = await self.post("/costs/import", json=payload, user_id=user_id, roles=roles)
        res.raise_for_status()
        return res.json()

    async def get_cost_writes(self, roles: list[str] | None = None) -> list[dict[str, Any]]:
        res = await self.get("/cost-writes", roles=roles)
        res.raise_for_status()
        return res.json()

    async def approve_cost_write(self, write_id: str, user_id: str, roles: list[str] | None = None, body: dict[str, Any] | None = None) -> dict[str, Any]:
        res = await self.post(f"/cost-writes/{write_id}/approve", json=body or {}, user_id=user_id, roles=roles)
        res.raise_for_status()
        return res.json()

    async def override_cost_write(self, write_id: str, body: dict[str, Any], user_id: str, roles: list[str] | None = None) -> dict[str, Any]:
        res = await self.post(f"/cost-writes/{write_id}/override", json=body, user_id=user_id, roles=roles)
        res.raise_for_status()
        return res.json()

    async def get_lot_costs(self, variant_id: int, supplier_id: str, roles: list[str] | None = None) -> list[dict[str, Any]]:
        res = await self.get("/lot-costs", params={"variant_id": variant_id, "supplier_id": supplier_id}, roles=roles)
        res.raise_for_status()
        return res.json()

    async def add_lot_cost(self, body: dict[str, Any], user_id: str, roles: list[str] | None = None) -> dict[str, Any]:
        res = await self.post("/lot-costs", json=body, user_id=user_id, roles=roles)
        res.raise_for_status()
        return res.json()

    async def request_cost_update(self, body: dict[str, Any], user_id: str, roles: list[str] | None = None) -> dict[str, Any]:
        res = await self.post("/cost-updates", json=body, user_id=user_id, roles=roles)
        res.raise_for_status()
        return res.json()

    async def get_proposals(self, roles: list[str] | None = None) -> list[dict[str, Any]]:
        res = await self.get("/proposals", roles=roles)
        res.raise_for_status()
        return res.json()

    async def get_proposal(self, proposal_id: str, roles: list[str] | None = None, lines: str | None = None) -> dict[str, Any]:
        res = await self.get(f"/proposals/{proposal_id}", params={"lines": lines} if lines else None, roles=roles)
        res.raise_for_status()
        return res.json()

    async def edit_proposal_line(self, proposal_id: str, line_id: str, payload: dict[str, Any], user_id: str, roles: list[str] | None = None,
                                 if_match: str | None = None, lines: str | None = None) -> dict[str, Any]:
        res = await self.patch(f"/proposals/{proposal_id}/lines/{line_id}", json=payload, params={"lines": lines} if lines else None, user_id=user_id, roles=roles,
                             extra_headers={"If-Match": if_match} if if_match else None)
        res.raise_for_status()
        return res.json()

    async def submit_proposal(self, proposal_id: str, user_id: str, roles: list[str] | None = None, if_match: str | None = None) -> dict[str, Any]:
        res = await self.post(f"/proposals/{proposal_id}/submit", json={}, user_id=user_id, roles=roles, extra_headers={"If-Match": if_match} if if_match else None)
        res.raise_for_status()
        return res.json()

    async def approve_proposal(self, proposal_id: str, user_id: str, roles: list[str] | None = None, if_match: str | None = None) -> dict[str, Any]:
        res = await self.post(f"/proposals/{proposal_id}/approve", json={}, user_id=user_id, roles=roles, extra_headers={"If-Match": if_match} if if_match else None)
        res.raise_for_status()
        return res.json()

    async def confirm_order(self, proposal_id: str, supplier_id: str, payload: dict[str, Any], user_id: str, roles: list[str] | None = None) -> dict[str, Any]:
        res = await self.post(f"/proposals/{proposal_id}/orders/{supplier_id}/confirm", json=payload, user_id=user_id, roles=roles)
        res.raise_for_status()
        return res.json()

    async def export_proposal(self, proposal_id: str, fmt: str, supplier_id: str | None = None, roles: list[str] | None = None) -> bytes:
        params: dict[str, Any] = {"format": fmt}
        if supplier_id:
            params["supplier_id"] = supplier_id
        res = await self.get(f"/proposals/{proposal_id}/export", params=params, roles=roles)
        res.raise_for_status()
        return res.content


class RoleMirrorClient:
    """Synchronous client used by the role-mirror relay. Calls procurement's internal endpoint with a ``bff`` service token only."""

    def __init__(self, base_url: str | None = None, timeout: float = 10.0) -> None:
        import httpx

        self._base = (base_url or os.environ.get("MMI_PROCUREMENT_URL", "http://procurement-service:8000")).rstrip("/")
        self._http = httpx.Client(timeout=timeout)

    def put_user_roles(self, user_id: str, roles: list[str], active: bool, revision: int) -> None:
        from urllib.parse import quote

        from .base import get_downstream_token

        token = get_downstream_token("api://mmi-procurement-service", ["bff"])
        res = self._http.put(f"{self._base}/internal/users/{quote(user_id, safe='')}/roles", json={"roles": roles, "active": active, "revision": revision},
                             headers={"Authorization": f"Bearer {token}", "X-User-ID": "bff"})
        res.raise_for_status()

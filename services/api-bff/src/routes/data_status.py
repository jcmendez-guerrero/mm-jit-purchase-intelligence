"""Feature 023: what the screens can say about the ERP data. The rule lives in inventory-service."""

from __future__ import annotations

from typing import Any

from auth.session import SessionData
from clients.inventory import InventoryClient
from fastapi import APIRouter, Depends
from routes.api import get_inventory_client
from routes.rbac import require_roles

READ = ("viewer", "buyer", "approver", "admin")          # a shop-only user has no screen with ERP data (feature 022)
router = APIRouter(tags=["status"])


@router.get("/data-status")
async def data_status(session: SessionData = Depends(require_roles(*READ)), inv: InventoryClient = Depends(get_inventory_client)) -> Any:
    return await inv.forward("GET", "/status/data", user_id=session.user_id, roles=session.roles)

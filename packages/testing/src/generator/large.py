"""The large synthetic dataset of feature 023 (research R13): 10,000 products by SKU, 1,096 days of movements and 50,000 access-audit entries. Fixed seed, never committed.

A product is a SKU, as in every screen (two SKUs share one ERP product, like in the base generator). Demand and stock come from ``generate``; only the audit is new here.
"""

from __future__ import annotations

import hashlib
import json
import random
from datetime import UTC, date, datetime, timedelta
from typing import Any

from .dataset import Dataset, GenerationConfig, generate

SEED = 20261225
END_DAY = date(2026, 11, 9)             # the day of the dashboard reference dataset
PRODUCTS, DAYS, AUDIT_ENTRIES = 10_000, 1096, 50_000
GENESIS = "0" * 64

REFUSED_PATHS = ("PUT /api/policies/global/*", "PUT /api/budget-caps", "GET /api/admin/audit", "PUT /api/stocking/SYN-000001", "POST /api/proposals")
ACTIONS = ("dashboard.exported", "admin.rerun", "audit.exported")


def large_dataset(products: int = PRODUCTS, days: int = DAYS, seed: int = SEED) -> Dataset:
    return generate(GenerationConfig(seed=seed, n_variants=products, months=(days - 0.5) / 30.4, end_day=END_DAY, n_suppliers=60))


def audit_entries(n: int = AUDIT_ENTRIES, days: int = DAYS, seed: int = SEED, prev_hash: str = GENESIS) -> list[dict[str, Any]]:
    """Rows of the gateway's ``audit_events``, oldest first and hash-chained like the real ones (services/api-bff/src/audit.py), so the chain check of the screen passes."""
    rng = random.Random(seed)
    last = datetime.combine(END_DAY, datetime.min.time(), UTC)
    seconds = sorted(rng.randrange(days * 86_400) for _ in range(n))
    rows = []
    for s in seconds:
        actor, kind, after = f"user-synthetic-{rng.randint(1, 12):02d}", rng.random(), None
        if kind < 0.3:
            action, entity, entity_id, after = "access.refused", "access", rng.choice(REFUSED_PATHS), {"reason": rng.choice(["forbidden_missing_role", "forbidden_mfa_stale"])}
        elif kind < 0.4:
            action, entity, entity_id, after = "roles.changed", "user_roles", f"user-synthetic-{rng.randint(1, 12):02d}", {"roles": ["viewer"], "active": True}
        else:
            action, entity, entity_id = rng.choice(ACTIONS), "admin_action", f"synthetic-{rng.randint(1, 500):03d}"
        body = {"ts": (last - timedelta(days=days - 1) + timedelta(seconds=s)).isoformat(), "actor": actor, "action": action, "entity": entity, "entity_id": entity_id, "before": None, "after": after}
        digest = hashlib.sha256((prev_hash + json.dumps(body, sort_keys=True, separators=(",", ":"))).encode()).hexdigest()
        rows.append({**body, "ts": datetime.fromisoformat(str(body["ts"])), "prev_hash": prev_hash, "hash": digest})
        prev_hash = digest
    return rows

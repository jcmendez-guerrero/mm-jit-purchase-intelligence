"""Feature 023: the replenishment, expiry and data alerts under every Panel filter, searched, sorted and paged. The rules are the ones of ``evaluate_risks`` and the scope is
the one of the cards, so the stockout card, the counts by severity and this list agree (FR-026)."""

from __future__ import annotations

from datetime import date
from typing import Any

from dashboard.kpis import EXPIRY_DAYS, Filters, variant_scope
from db.tables import variants
from mmi_common.paging import PageQuery, fold, paginate
from risk.daily import evaluate_risks
from sqlalchemy import select
from sqlalchemy.engine import Connection

TYPES = ("stockout", "expiry", "data_quality")                                    # also the default order
GRAVITY = {"out_of_stock": 5, "imminent": 4, "below_reorder_point": 3, "expired": 2, "near": 1}
STOCKOUT = ("out_of_stock", "imminent", "below_reorder_point")


def risk_page(conn: Connection, today: date, f: Filters, query: PageQuery, risk_type: str | None = None, severity: str | None = None) -> dict[str, Any]:
    scope = variant_scope(conn, f)
    names = {r.external_id: r.name for r in conn.execute(select(variants.c.external_id, variants.c.name)).all()}
    rows = []
    for r in evaluate_risks(conn, warehouse_id=f.warehouse_id, as_of=today, expiry_horizon_days=EXPIRY_DAYS):
        if (vid := r["variant_id"]) not in scope:
            continue
        level = None if r["risk_type"] == "data_quality" else r["explanation_key"].rsplit(".", 1)[1]
        p = r["params"]
        rows.append(((vid, r["explanation_key"], p.get("batch_number") or "", p.get("expiry_date") or ""), {
            "sku": r["sku"], "name": names.get(vid), "risk_type": r["risk_type"], "explanation_key": r["explanation_key"], "severity": level,
            "available": p.get("available"), "expiry_date": p.get("expiry_date"), "params": p}))
    rows.sort(key=lambda t: (TYPES.index(t[1]["risk_type"]), -GRAVITY[t[1]["severity"]] if t[1]["risk_type"] == "stockout" else 0, t[1]["expiry_date"] or "", fold(t[1]["sku"]), t[0], t[1]["params"].get("quantity") or 0))
    counts = dict.fromkeys(STOCKOUT, 0)                                            # one stockout alert per product, so these are products
    for _k, i in rows:
        if i["severity"] in counts:
            counts[i["severity"]] += 1
    page, info = paginate(rows, query, key=lambda t: t[0], sku=lambda t: t[1]["sku"], search=lambda t: (t[1]["sku"], t[1]["name"]),
                          keep=lambda t: risk_type in (None, t[1]["risk_type"]) and severity in (None, t[1]["severity"]),
                          sorts={"sku": lambda t: t[1]["sku"] or None, "name": lambda t: t[1]["name"], "severity": lambda t: GRAVITY.get(t[1]["severity"]),
                                 "available": lambda t: t[1]["available"], "expiry": lambda t: t[1]["expiry_date"]})
    return {"page_info": info, "items": [i for _k, i in page], "severities": counts}

"""Inputs and outputs of proposal generation. Plain immutable data: the engine is a pure function of ProposalInputs."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

RULES_VERSION = "1.0.0"
TICKS = 10_000                    # integer money unit: 1/10000 EUR, so no float ever touches a cost
DEFAULT_LEAD_DAYS = 7
REVIEW_DAYS = 7                   # the weekly review period: protection horizon = review + supplier lead time


def ticks(amount: Decimal) -> int:
    return int((amount * TICKS).to_integral_value(rounding="ROUND_HALF_UP"))


def money(t: int) -> Decimal:
    return Decimal(t) / TICKS


@dataclass(frozen=True)
class HorizonForecast:
    mean: float | None
    quantiles: dict[str, int]


@dataclass(frozen=True)
class Forecast:
    horizons: dict[int, HorizonForecast]
    policy: str
    eligible: bool
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class Discount:
    """A supplier order discount. ``basis`` is what the threshold measures (order value in EUR, or units on the order);
    ``kind`` percent takes ``value`` percent off the subtotal, amount takes ``value`` EUR. The best qualifying tier applies."""
    kind: str                          # percent / amount
    basis: str                         # order_value / order_units
    threshold: Decimal
    value: Decimal


@dataclass(frozen=True)
class Offer:
    supplier_id: str
    unit_cost: Decimal                 # with recargo
    cost_id: str | None = None
    source: str = "manual"
    cost_status: str = "ok"            # ok / stale (blocked costs never become offers)
    pack_size: int = 1
    lead_time_days: int = DEFAULT_LEAD_DAYS
    min_order_qty: int = 0
    preferred: bool | None = None      # None = inherit the supplier's preference
    terms_info: tuple[tuple[str, Any], ...] = ()   # which terms versions and sources produced this offer's values (for the explanation)


@dataclass(frozen=True)
class VariantInput:
    variant_id: int
    product_id: int
    on_hand: int
    forecast: Forecast
    service_level: Decimal
    offers: tuple[Offer, ...]
    inbound: tuple[tuple[int, int], ...] = ()      # (qty, days until arrival)
    expiring_qty: int = 0                         # units that expire before the end of the horizon
    clinical_critical: bool = False
    soon_need: int = 0                            # units needed in the following review period (top-up candidate)
    safety_override: int | None = None            # approved safety-stock override (units); None = the engine's recommendation
    min_units: int | None = None                  # policy minimum on-hand position
    max_units: int | None = None                  # policy cap on the order-up-to level
    floor_units: int = 0                          # always-stocked floor
    monthly_check: bool = False                   # always-stocked and nothing bought for 30 days: at least one unit
    policy_info: tuple[tuple[str, Any], ...] = () # which policy fields applied, each {"source": "scope:key", "revision": n} (for the explanation), plus the stocking mode
    review_days: int | None = None                # the replenishment cadence policy (days between purchase reviews); None keeps the weekly default (feature 011)
    special_qty: int = 0                          # open special-order units not yet ordered (feature 022): added to the need, never deferred by a cap


@dataclass(frozen=True)
class SupplierTermsIn:
    supplier_id: str
    min_order_value: Decimal | None = None
    min_qty_for_delivery: int | None = None
    free_delivery_threshold: Decimal | None = None
    delivery_charge: Decimal | None = None
    discounts: tuple[Discount, ...] = ()
    preferred: bool = False
    disabled: bool = False
    version: int | None = None
    # MMI-6: the first day an order is accepted (order days and cutoff already applied, local time) and the days the supplier delivers on.
    # None / () means no rule: the group date is today plus the lead time. Part of the inputs hash, so a changed schedule is a new proposal.
    next_order_date: date | None = None
    delivery_weekdays: tuple[int, ...] = ()


@dataclass(frozen=True)
class Overrides:
    fixed_supplier: dict[int, str] = field(default_factory=dict)       # variant_id -> supplier_id
    fixed_qty: dict[int, int] = field(default_factory=dict)            # variant_id -> units
    excluded: dict[int, frozenset[str]] = field(default_factory=dict)  # variant_id -> suppliers not to use


@dataclass(frozen=True)
class ProposalInputs:
    today: date
    variants: tuple[VariantInput, ...]
    suppliers: dict[str, SupplierTermsIn]
    budget: Decimal | None = None
    overrides: Overrides = field(default_factory=Overrides)
    max_lead_days: int = 21
    risk_penalty_ticks_per_unit_day: int = 100         # 0.01 EUR per unit per extra day of lead time
    terms_versions: dict[str, Any] = field(default_factory=dict)   # supplier_id -> {"supplier": n, "overrides": {variant_id: n}} (FR-026)
    policy_versions: dict[str, Any] = field(default_factory=dict)  # "scope:key" -> revision used (FR-026)
    # Where the forecast came from (FR-026). Recorded, never hashed: the same numbers from another run or dataset must give the same result.
    forecast_run_id: str | None = field(default=None, metadata={"hash": False})
    dataset_version_id: str | None = field(default=None, metadata={"hash": False})
    # Caps (feature 011), last so existing positional construction keeps working.
    budget_source: str | None = None                                   # which global cap supplies `budget`: "global_week" or "global_month"
    supplier_budgets: dict[str, Decimal] = field(default_factory=dict)  # supplier_id -> weekly cap in force; the tighter of it and the global cap binds
    defer_for_cap: bool = False                                        # the weekly proposal may leave non-critical needed lines out when a cap binds; scenarios report instead


def canonical(obj: Any) -> str:
    def default(o: Any) -> Any:
        if isinstance(o, Decimal):
            return str(o)
        if isinstance(o, date):
            return o.isoformat()
        if isinstance(o, (set, frozenset)):
            return sorted(o)
        if hasattr(o, "__dataclass_fields__"):
            return {k: getattr(o, k) for k, f in o.__dataclass_fields__.items() if f.metadata.get("hash", True)}
        raise TypeError(type(o))

    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=default)


def inputs_hash(inputs: ProposalInputs, rule_versions: dict[str, str]) -> str:
    return hashlib.sha256((canonical(inputs) + canonical(rule_versions)).encode()).hexdigest()

"""Core tables for schema ``inventory`` (mirrors migrations/versions/0001_inventory.py).

Keys are Siweb ids (AGENTS.md rule 5: products are keyed by ``variant_id``). Free-text notes have no column,
only ``has_note``. The schema comes from the role's search_path, so the unit tests run on SQLite.
"""

from __future__ import annotations

from mmi_common.outbox import applied_table, inbox_table, outbox_table
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    ColumnElement,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    UniqueConstraint,
    false,
    select,
)

metadata = MetaData()
ALL_WAREHOUSES = -1   # company-wide snapshot until per-warehouse lots are synced
UNASSIGNED_WAREHOUSE = 0

warehouses = Table(
    "warehouses", metadata,
    Column("external_id", Integer, primary_key=True, autoincrement=False),
    Column("name", String(120), nullable=False),
    Column("is_unassigned", Boolean, nullable=False, default=False),
)
products = Table(
    "products", metadata,
    Column("external_id", Integer, primary_key=True, autoincrement=False),
    Column("name", String(200), nullable=False),
    Column("status", String(12), nullable=False, default="active"),  # active / discontinued
    Column("missed_syncs", Integer, nullable=False, default=0),
    Column("vat_rate", Numeric(5, 2)),                               # ERP rate only (feature 022): set when all variants agree, never a buyer value
    Column("clinical_critical", Boolean, nullable=False, default=False),
    Column("family", String(120)),                                    # ERP category (product or variant) as synchronised: a dashboard filter option only
    Column("product_type", String(40)),                               # as sent by the ERP; "service" marks its variants as services
    Column("unit_of_measure", String(20)),                            # an absent value keeps the stored one
    Column("brand", String(120)),                                     # an absent value keeps the stored one
)
variants = Table(
    "variants", metadata,
    Column("external_id", Integer, primary_key=True, autoincrement=False),  # Siweb variant_id
    Column("product_id", Integer, ForeignKey("products.external_id")),
    Column("sku", String(60)),
    Column("name", String(200)),
    Column("pack_size", Integer),
    Column("uom", String(20)),
    Column("reorder_point", Integer),
    Column("price", Numeric(18, 6)),  # selling price in EUR, used only to rank value (ABC)
    Column("price_confirmed_at", DateTime(timezone=True)),  # last successful sync that carried this price (stale after 7 days)
    Column("is_service", Boolean, nullable=False, server_default=false()),  # MMI 004: services are shown but never enter stock, demand, forecasts or risks
    Column("erp_vat_rate", Numeric(5, 2)),                           # feature 022: last rate the ERP sent for this variant
    Column("is_infinite_stock", Boolean, nullable=False, server_default=false()),  # feature 022: no snapshot; out of stock export, risks and coverage
    Column("status", String(12), nullable=False, server_default="active"),   # active / inactive (the ERP says so) / discontinued (no longer listed)
    Column("missed_syncs", Integer, nullable=False, server_default="0"),
    Column("erp_cost_vat_rate", Numeric(5, 2)),                      # feature 022 (FR-012): purchase tax rate the ERP sent last; informative
)
stock_snapshots = Table(
    "stock_snapshots", metadata,
    Column("variant_id", Integer, nullable=False),
    Column("warehouse_id", Integer, nullable=False),
    Column("snapshot_date", Date, nullable=False),
    Column("on_hand", Integer, nullable=False),
    Column("available", Integer, nullable=False),
    Column("reserved", Integer, nullable=False),
    Column("allocated", Integer),                                     # from total_allocated; null when the ERP sends none, never 0
    UniqueConstraint("variant_id", "warehouse_id", "snapshot_date", name="uq_snapshot"),
)
stock_lots = Table(
    "stock_lots", metadata,
    Column("variant_id", Integer, nullable=False),
    Column("warehouse_id", Integer, nullable=False),
    Column("batch_number", String(60)),
    Column("expiry_date", Date),
    Column("quantity", Integer, nullable=False),
    Column("seen_at", DateTime(timezone=True), nullable=False),
)
stock_movements = Table(
    "stock_movements", metadata,
    Column("external_id", BigInteger, primary_key=True, autoincrement=False),
    Column("created_at_utc", DateTime(timezone=True)),
    Column("created_at_raw", String(40), nullable=False),
    Column("variant_id", Integer, nullable=False),
    Column("warehouse_id", Integer, nullable=False),
    Column("quantity", Integer, nullable=False),
    Column("movement_type", String(40)),
    Column("reason", String(40), nullable=False),
    Column("reference_type", String(40)),
    Column("reference_id", String(60)),                               # text in the ERP (feature 022), stored unchanged
    Column("reference_number", String(60)),
    Column("batch_number", String(60)),
    Column("expiry_date", Date),
    Column("unit_cost", Numeric(18, 6)),
    Column("has_note", Boolean, nullable=False, default=False),
    Column("quarantined", Boolean, nullable=False, default=False),
    Column("quarantine_codes", String(120)),
)
sync_status = Table(                                                   # feature 022: one row per kind, replaced by each status event
    "sync_status", metadata,
    Column("kind", String(20), primary_key=True),
    Column("state", String(12), nullable=False),
    Column("reason", String(40)),
    Column("last_run_at", DateTime(timezone=True), nullable=False),
    Column("last_success_at", DateTime(timezone=True)),
    Column("cycle_started_at", DateTime(timezone=True)),
    Column("processed", Integer),
    Column("expected", Integer),
    Column("stored", Integer, nullable=False, default=0),
    Column("known", Integer, nullable=False, default=0),
    Column("in_review", Integer, nullable=False, default=0),
    Column("first_load_done", Boolean, nullable=False, default=False),
)
sync_issues = Table(                                                   # feature 022: data problems of records that were not stored as movements
    "sync_issues", metadata,
    Column("kind", String(20), primary_key=True),
    Column("entity", String(20), primary_key=True),
    Column("external_id", String(40), primary_key=True),               # "-" for records without an identifier
    Column("code", String(40), primary_key=True),
    Column("variant_id", Integer),
    Column("first_seen_at", DateTime(timezone=True), nullable=False),
    Column("last_seen_at", DateTime(timezone=True), nullable=False),
    Column("confirmed_at", DateTime(timezone=True)),                   # null: not listed or counted (stock_mismatch before its second difference)
    Column("resolved_at", DateTime(timezone=True)),
    Index("ix_sync_issues_open", "resolved_at", "confirmed_at"),
)


def is_sold() -> ColumnElement[bool]:
    """Variants that are still bought and sold: no stock-out risk or proposal for the others (exported as discontinued), whose last stock may be 0 for ever."""
    gone = select(products.c.external_id).where(products.c.status == "discontinued")
    return (variants.c.status == "active") & (variants.c.product_id.is_(None) | variants.c.product_id.not_in(gone))


outbox = outbox_table(metadata)
inbox = inbox_table(metadata)
sync_applied = applied_table(metadata)                                # feature 022: a late event never replaces newer data

demand_observations = Table(
    "demand_observations", metadata,
    Column("variant_id", Integer, primary_key=True, autoincrement=False),
    Column("warehouse_id", Integer, primary_key=True, autoincrement=False),
    Column("day", Date, primary_key=True),
    Column("demand_qty", Integer, nullable=False),
    Column("censored", Boolean, nullable=False, default=False),
    Column("lineage", String(32), nullable=False),  # hash of the contributing movement ids
)
flow_series = Table(
    "flow_series", metadata,
    Column("variant_id", Integer, primary_key=True, autoincrement=False),
    Column("warehouse_id", Integer, primary_key=True, autoincrement=False),
    Column("day", Date, primary_key=True),
    Column("flow", String(30), primary_key=True),
    Column("qty", Integer, nullable=False),
)
stock_history = Table(
    "stock_history", metadata,
    Column("variant_id", Integer, primary_key=True, autoincrement=False),
    Column("warehouse_id", Integer, primary_key=True, autoincrement=False),
    Column("day", Date, primary_key=True),
    Column("on_hand_reconstructed", Integer, nullable=False),
    Column("censored", Boolean, nullable=False, default=False),
    Column("reconciled_ok", Boolean, nullable=False, default=True),
)
data_quality_metrics = Table(
    "data_quality_metrics", metadata,
    Column("day", Date, primary_key=True),
    Column("metric", String(60), primary_key=True),
    Column("value", Numeric(18, 6), nullable=False),
)
config_loss_cutover = Table(
    "config_loss_cutover", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("effective_date", Date, nullable=False),
    Column("changed_by", String(120), nullable=False),
    Column("changed_at", DateTime(timezone=True), nullable=False),
)
review_decisions = Table(
    "review_decisions", metadata,
    Column("external_id", BigInteger, primary_key=True, autoincrement=False),
    Column("decision", String(10), nullable=False),  # confirm / ignore
    Column("decided_by", String(120), nullable=False),
    Column("decided_at", DateTime(timezone=True), nullable=False),
)

product_segments = Table(
    "product_segments", metadata,
    Column("variant_id", Integer, primary_key=True, autoincrement=False),
    Column("abc", String(1), nullable=False),
    Column("xyz", String(1), nullable=False),
    Column("pattern", String(14), nullable=False),  # smooth / intermittent / lumpy / new / discontinued
    Column("forecast_eligible", Boolean, nullable=False),
    Column("reason", String(200), nullable=False),  # comma-separated reason codes; empty when eligible
    Column("metrics", JSON, nullable=False),        # the numbers behind the labels (rationale)
    Column("computed_at", DateTime(timezone=True), nullable=False),
    Column("run_id", String(36), nullable=False),
    Column("config_version_id", String(36)),                           # feature 018: thresholds' configuration version; NULL on older rows
    Column("method", String(30)),                                      # feature 018: method mapped to the class; NULL on older rows
)
service_level_config = Table(
    "service_level_config", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("scope", String(10), nullable=False),    # abc / critical / sparse / product
    Column("key", String(20), nullable=False),      # A/B/C, "*", or the product id
    Column("target", Numeric(5, 4), nullable=False),
    Column("valid_from", DateTime(timezone=True), nullable=False),
    Column("changed_by", String(120), nullable=False),
)
criticality_changes = Table(
    "criticality_changes", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("product_id", Integer, nullable=False),
    Column("clinical_critical", Boolean, nullable=False),
    Column("changed_by", String(120), nullable=False),
    Column("changed_at", DateTime(timezone=True), nullable=False),
)

inbound_lines = Table(
    "inbound_lines", metadata,
    Column("order_id", String(36), primary_key=True),
    Column("variant_id", Integer, primary_key=True, autoincrement=False),
    Column("proposal_id", String(36), nullable=False),
    Column("supplier_id", String(36), nullable=False),
    Column("qty", Integer, nullable=False),
    Column("confirmed_at", DateTime(timezone=True), nullable=False),
)


# ---- MMI 002 (migration 0005): category history, demand rules, dashboard aggregates, lot-cost projection, audit ----
segment_history = Table(
    "segment_history", metadata,
    Column("id", BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True),
    Column("variant_id", Integer, nullable=False, index=True),
    Column("changed_at", DateTime(timezone=True), nullable=False),
    Column("abc", String(1), nullable=False),
    Column("xyz", String(1), nullable=False),
    Column("pattern", String(14), nullable=False),
    Column("critical", Boolean, nullable=False, default=False),         # manual flag, never inferred
    Column("reason_key", String(60), nullable=False),                    # why the category changed (stable code)
    Column("run_id", String(36), nullable=False),
)
demand_exclusions = Table(
    "demand_exclusions", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("variant_id", Integer),                                       # NULL = all products
    Column("from_day", Date, nullable=False),
    Column("to_day", Date, nullable=False),
    Column("reason", String(500), nullable=False),                       # a pick-list code (older rows may hold free text); never copied into the audit
    Column("reason_detail", String(100)),                                # short optional detail, shown to admins only (feature 011)
    Column("active", Boolean, nullable=False, default=True),             # reversible: deactivate, never delete
    Column("revision", Integer, nullable=False, default=1),
    Column("changed_by", String(120), nullable=False),
)
censoring_rules = Table(
    "censoring_rules", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("rule", String(40), nullable=False),
    Column("scope", String(10), nullable=False, server_default="global"),   # global / segment / product (feature 011)
    Column("key", String(40), nullable=False, server_default="*"),           # '*', a segment (critical, A, B, C, sparse) or a variant id (never shown)
    Column("value", Integer, nullable=False),
    Column("valid_from", Date, nullable=False),
    Column("revision", Integer, nullable=False, default=1),
    Column("changed_by", String(120), nullable=False),
    Index("uq_censoring_rules_revision", "rule", "scope", "key", "revision", unique=True),          # a second save that took the same revision fails here (migration 0010)
)
agg_daily_kpis = Table(
    "agg_daily_kpis", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("day", Date, nullable=False, index=True),
    Column("warehouse_id", Integer),
    Column("category_id", String(40)),
    Column("supplier_id", String(36)),
    Column("inventory_value", Numeric(18, 4), nullable=False),           # quantity per lot x lot acquisition cost (FR-041)
    Column("valued_with_estimate_count", Integer, nullable=False, default=0),
    Column("coverage_days_avg", Numeric(10, 2)),
    Column("stockout_risk_count", Integer, nullable=False, default=0),
    Column("expiring_value", Numeric(18, 4), nullable=False, default=0),
    Column("refreshed_at", DateTime(timezone=True), nullable=False),
    # MMI 006 (migration 0007): executive dashboard figures stored with the daily history
    Column("capital_tied_up", Numeric(18, 4)),
    Column("demand_units", Integer),
    Column("forecast_units", Numeric(18, 2)),
    Column("origin", String(20), nullable=False, default="erp_sync", server_default="erp_sync"),
)
agg_demand_trend = Table(
    "agg_demand_trend", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("day", Date, nullable=False, index=True),
    Column("scope_key", String(40), nullable=False),                     # variant id or segment key
    Column("actual_qty", Numeric(18, 4)),                                # ERP-derived demand only
    Column("estimated_qty", Numeric(18, 4)),                             # imported estimates, kept apart and labelled
    Column("forecast_mean", Numeric(18, 4)),
    Column("forecast_low", Numeric(18, 4)),
    Column("forecast_high", Numeric(18, 4)),
)
agg_abc_xyz = Table(
    "agg_abc_xyz", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("day", Date, nullable=False, index=True),
    Column("abc", String(1), nullable=False),
    Column("xyz", String(1), nullable=False),
    Column("variant_count", Integer, nullable=False),
    Column("value", Numeric(18, 4), nullable=False),
)
lot_cost_projection = Table(
    "lot_cost_projection", metadata,
    Column("variant_id", Integer, primary_key=True, autoincrement=False),
    Column("supplier_id", String(36), primary_key=True),
    Column("lot", String(60), primary_key=True),
    Column("unit_cost", Numeric(18, 4), nullable=False),                 # Recargo-inclusive acquisition cost (never PVP)
    Column("source", String(20), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)
audit_events = Table(
    "audit_events", metadata,
    Column("id", BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True),
    Column("ts", DateTime(timezone=True), nullable=False),
    Column("actor", String(120), nullable=False),
    Column("action", String(40), nullable=False),
    Column("entity", String(30), nullable=False),
    Column("entity_id", String(60), nullable=False),
    Column("before", JSON),
    Column("after", JSON),
    Column("prev_hash", String(64), nullable=False, unique=True),
    Column("hash", String(64), nullable=False),
)


# ---- feature 018: data quality and forecast intelligence (migration 0008) ----
data_quality_snapshot = Table(
    "data_quality_snapshot", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("variant_id", Integer, nullable=False, index=True),
    Column("period_start", Date, nullable=False),
    Column("period_end", Date, nullable=False),
    Column("days_in_period", Integer, nullable=False),
    Column("days_with_data", Integer, nullable=False),
    Column("coverage_ratio", Numeric(7, 6), nullable=False),
    Column("gap_days", JSON, nullable=False),                          # compact date ranges
    Column("rejected_count", Integer, nullable=False, default=0),
    Column("quarantined_count", Integer, nullable=False, default=0),
    Column("ambiguous_count", Integer, nullable=False, default=0),
    Column("reason_counts", JSON, nullable=False),                     # reason code -> count; never free text
    Column("excluded_by_type", JSON, nullable=False),                  # movement type -> count excluded from demand
    Column("anomaly_count", Integer, nullable=False, default=0),
    Column("censored_days", Integer, nullable=False, default=0),
    Column("origin", String(12), nullable=False),                      # erp / local_export; never mixed in one row
    Column("config_version_id", String(36), nullable=False),
    Column("dataset_version_id", String(36)),
    Column("input_hash", String(64), nullable=False),
    Column("built_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("variant_id", "period_start", "period_end", "config_version_id", "input_hash", name="uq_quality_snapshot_inputs"),
)
anomaly_flags = Table(
    "anomaly_flags", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("variant_id", Integer, nullable=False, index=True),
    Column("day", Date, nullable=False),
    Column("rule_id", String(30), nullable=False),                     # mad_outlier / p95_cap / negative_qty
    Column("original_value", Numeric(18, 4), nullable=False),          # never edited
    Column("decision", String(10), nullable=False, default="pending"), # pending / accepted / excluded
    Column("decided_by", String(120)),
    Column("decided_at", DateTime(timezone=True)),
    Column("reason_code", String(20)),                                 # enumerated, never free text
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("variant_id", "day", "rule_id", name="uq_anomaly_flag"),
)
portfolio_aggregate = Table(
    "portfolio_aggregate", metadata,
    Column("variant_id", Integer, primary_key=True, autoincrement=False),
    Column("origin", String(12), nullable=False),
    Column("abc", String(1), nullable=False),
    Column("xyz", String(1), nullable=False),
    Column("pattern", String(14), nullable=False),
    Column("intermittent", Boolean, nullable=False, default=False),
    Column("coverage_ratio", Numeric(7, 6)),
    Column("rejected_share", Numeric(7, 6)),
    Column("anomaly_share", Numeric(7, 6)),
    Column("eligibility", String(20), nullable=False, default="pending"),   # pending until a forecast run for the variant arrives
    Column("confidence", String(10)),
    Column("received_run_id", String(36)),
    Column("received_at", DateTime(timezone=True)),
    Column("category", String(120)),
    Column("supplier", String(120)),
)

# Indexes the migrations create (0001, 0003) that the model did not declare, so the model and the migrated database agree (feature 011, T089).
Index("ix_movements_variant_created", stock_movements.c.variant_id, stock_movements.c.created_at_utc)
Index("ix_service_level_lookup", service_level_config.c.scope, service_level_config.c.key, service_level_config.c.valid_from)

# Data Model: Real ERP data for forecasts

Each service changes only its own schema. All columns are additive except `stock_movements.reference_id`.

## inventory (migration `0012_erp_documented_fields.py`)

| Table | Change | Rule |
| --- | --- | --- |
| `products` | `product_type` String(40), nullable | As sent by the ERP |
| `products` | `unit_of_measure` String(20), nullable | An absent value keeps the stored one |
| `products` | `brand` String(120), nullable | An absent value keeps the stored one |
| `products` | `family` (exists) | Holds the ERP `category`, from the product or the variant; no second column |
| `products` | `vat_rate` (exists) | ERP rate only: set from `variant_details` when all variants that have a rate agree, also those of earlier batches; otherwise unchanged. No buyer value is ever stored here (research R6) |
| `stock_snapshots` | `allocated` Integer, nullable | From `total_allocated`; null when the ERP sends none, never 0 |
| `variants` | `is_infinite_stock` Boolean, not null, default false | True: no snapshot, and left out of stock export, risks and coverage |
| `variants` | `status` String(12), not null, default `active` (migration `0014_variant_status.py`) | `inactive`: the ERP sends `is_active` false. `discontinued`: missing from three complete lists in a row; it returns if listed again. Only `active` variants of a product that is not discontinued have stock-out risks, enter proposals and can be forecast; the stock export sends the others with `status` `discontinued`, so customer special orders for them are flagged. An `inactive` variant keeps its expiry risk and value, since its lots may still exist; a `discontinued` one has none |
| `variants` | `missed_syncs` Integer, not null, default 0 (`0014`) | Complete lists in a row without the variant |
| `variants` | `erp_cost_vat_rate` Numeric(5,2), nullable (`0014`) | Last purchase tax rate the ERP sent; informative, no calculation uses it |
| `variants` | `erp_vat_rate` Numeric(5,2), nullable | Last rate the ERP sent for the variant; an absent value keeps it |
| `variants` | `is_service` (exists) | Derived: the product's `product_type` is `service` |
| `variants` | `pack_size`, `uom` (exist) | Never overwritten by an absent value |
| `stock_movements` | `reference_id` BigInteger → String(60) | Stored unchanged |
| `stock_movements` | `movement_type` String(10) → String(40) (`0014`) | The ERP does not document its values |

### `sync_status` (new): one row per kind, replaced by each status event

| Column | Type | Notes |
| --- | --- | --- |
| `kind` | String(20), key | warehouses, products, variants, movements, lots, supplier_costs |
| `state` | String(12) | `committed`, `partial`, `failed`, `blocked`, `never` |
| `reason` | String(40), nullable | `contract_drift`, `token_rejected`, `check_required`, `budget`, `few_rows`, `error` |
| `last_run_at`, `last_success_at` | timestamp with zone | |
| `cycle_started_at` | timestamp with zone, nullable | Start of the current or last cycle |
| `processed`, `expected` | Integer, nullable | Progress of the current cycle |
| `stored`, `known`, `in_review` | Integer | Last run. `received = stored + known + in_review` (FR-023). The unit is what the kind reads: rows of a list, movements, variants for `lots`, products for `supplier_costs`. An item with a problem counts once, as in review, also when part of it is stored. A service without a stock detail is counted in review but not listed, because the connector cannot tell that it is a service |
| `first_load_done` | Boolean | True after the first complete cycle and never reset |

An older event (`occurred_at` before the stored one) is ignored.

### `sync_applied` (new, migration `0013_sync_applied.py`)

| Column | Type | Notes |
| --- | --- | --- |
| `kind`, `external_id` | String(20), Integer | Together the key. Kinds: `warehouses`, `products`, `variants`, `lots`, `tax_rates` (both by variant) |
| `announced_at` | timestamp with zone | `occurred_at` of the last event applied to the item. An older event leaves the item unchanged |

A product absent from a complete list also gets a row, so an older list cannot bring it back.

### `sync_issues` (new): data problems of records that were not stored as movements

| Column | Type | Notes |
| --- | --- | --- |
| `kind`, `entity`, `external_id`, `code` | String(20), String(20), String(40), String(40) | Together the key. `external_id` is `-` for records without an identifier, so they share one row per kind and code |
| `variant_id` | Integer, nullable | Used to show the SKU |
| `first_seen_at`, `last_seen_at` | timestamp with zone | |
| `confirmed_at` | timestamp with zone, nullable | Equal to `first_seen_at`, except for `stock_mismatch`. While null, the issue is not listed or counted |
| `resolved_at` | timestamp with zone, nullable | See below |

Movements quarantined with a usable shape stay in `stock_movements` and its review list; only those rejected for their shape appear here, with entity `movement`.

Codes: `missing_stock`, `unusable_stock_detail`, `stock_mismatch`, `negative_stock`, `malformed_record`, `malformed_expiry`, `detail_not_found`. No free text and no values.

`negative_stock` has kind `variants` for a negative total and `lots` for a negative level, also when the total is positive. The figure is kept as reported; the stock export sends only lots with a positive quantity.

`stock_mismatch` compares the sum of the levels with the variant's latest total, only when new stock detail arrives. The first difference creates the row with `confirmed_at` null, a second consecutive one sets it, and a match closes the row. A variant with unlimited stock is not compared, and becoming unlimited closes its open row.

An issue is resolved when the first of these happens:

- the next good record of the same item arrives;
- its kind completes a cycle that started after `last_seen_at`: the item was read without the problem, or the ERP no longer lists it. This closes `detail_not_found` for deleted items and records without an identifier;
- its variant or its product becomes discontinued;
- its product becomes a service, for `missing_stock` and `unusable_stock_detail`. A service never opens these two.

A rejected movement (entity `movement`) is read only once, so completed cycles do not close it: it stays open until the movement is read correctly, for example after moving the position back.

## procurement (migration `0018_erp_supplier_details.py`)

| Table | Change | Rule |
| --- | --- | --- |
| `erp_supplier_links` | `supplier_reference` String(80), nullable | |
| `erp_supplier_links` | `is_preferred` Boolean, not null, default false | Informative; does not change how proposals choose a supplier |
| `erp_supplier_links` | `lead_time_days`, `min_order_qty` Integer, nullable | Last terms the ERP sent, kept while the link has no cost; an absent value keeps the stored one |
| `erp_supplier_links` | `removed_at` timestamp with zone, nullable | Set when a successful answer for the product no longer lists the supplier, cleared if it returns. Costs are kept. For cost writes, a removed link counts as no link |
| `product_refs` | `erp_vat_rate` Numeric, same precision as `vat_rate`, nullable | Last rate the ERP sent; an absent value keeps it. Used to show a difference and to return to it |
| `product_refs` | `vat_source` gains the value `erp` | `buyer` is never replaced by `erp` |
| `supplier_review_items` | new kinds `vat_differs`, `vat_conflict`, `link_removed` | One open item per product and kind; per product and supplier for `link_removed` |

Effective VAT rate of a product: the buyer's; else the ERP's when all variants agree; else none.

`sync_applied` (new, migration `0019_sync_applied.py`) has the same columns as in inventory. Kinds: `supplier_costs` (by product) and `tax_rates` (by variant).

## integration (migrations `0002_contract_checks.py`, `0003_run_cycle.py`)

`sync_runs` gains `cycle_started_at` and `cycle_processed` (nullable): start of the cycle the run belongs to and items processed since then. Null for lists read whole in one run.

### `contract_checks` (new)

| Column | Type | Notes |
| --- | --- | --- |
| `kind` | String(20), key | |
| `shapes_version` | String(10) | A new version requires a new check |
| `result` | String(16) | `match`, `differs`, `not_verifiable`, `accepted` (the owner accepted a `not_verifiable` kind) |
| `findings` | JSON | `[{field, problem, expected, found}]`: names and types only |
| `checked_at` | timestamp with zone | |

`rate_budget_log` (exists, unused) holds one row per minute. Its column `hour_bucket` stores the minute; rows older than two hours are deleted at the start of a run.

`import_errors` (exists) also receives issues from the snapshot and per-item kinds.

`sync_checkpoints.backfill_cursor` (exists, JSON) also holds, for per-item kinds, the start of the cycle and the identifiers listed at that moment, so later runs of the cycle do not list them again.

## States of a kind

```text
never ──check passes or accepted──> partial ──cycle complete──> committed
  │                                    ▲                            │
  └─no passing check─> blocked         └──── next cycle ────────────┤
                                                                    └─ drift / rejected access ─> failed
failed ──next good run──> partial or committed
```

While a kind is `failed` or `blocked`, the data already stored stays in use.

# Contract: API and job

Every interface below is registered or updated through Agent 00 before code, with its schema and a contract test (Constitution IV).

## inventory-service

### `GET /status/sources` (admin): additive

Adds `sync`: `[{kind, state, reason, last_run_at, last_success_at, processed, expected, stored, known, in_review, first_load_done}]`. Existing fields are unchanged. The gateway's `GET /api/admin/status` passes it through under `freshness`.

### `GET /sync-issues` (viewer and above): new

Query: `limit` up to 200, `offset`. Only open, confirmed issues are returned; resolved ones are not. Response (`sync_issues_page.v1`): `{total, items: [{sku, kind, entity, code, first_seen_at, last_seen_at}]}`. `sku` is null when the entity is not a variant. Variant ids are not returned. The gateway exposes it as `GET /api/data-quality/sync-issues`.

### `GET /export/stock` (service): changed behaviour

Unlimited variants, and variants that never had a stock figure, are left out. Each variant carries its own latest snapshot and gains `as_of`. A variant no longer sold is sent with `status` `discontinued`. Consumer: procurement-service, which must create no line for a variant that is left out or discontinued.

### `GET /receipts` (service): changed type

`reference` is always text or null; today it can be a number. Consumer: procurement-service, whose reader already accepts both, so the deployment order does not matter.

### `GET /dashboard/skus/{sku}` (viewer and above): additive

The `dashboard_sku` document gains `is_infinite_stock` (boolean, default false). When true, stock, coverage and risk figures are null. The gateway's `GET /api/dashboard/skus/{sku}` passes it through.

## procurement-service

`GET /costs` gains `supplier_reference`, `is_preferred` and `link_removed_at`, and `GET /api/costs` passes them through. A link in force that has no cost in the ERP and no current cost here is a row of its own with `status: missing_cost`: `id`, `version`, the costs and `verified_at` are null, and `lead_time_days` and `min_order_qty` come from the link. `GET /suppliers/{supplier_id}/links` lists it with `cost` and `verified_at` null. `GET /api/suppliers/review-items` can return the new kinds `vat_differs`, `vat_conflict` and `link_removed`.

## Screens (es-ES, texts in the shared catalogue)

| Screen | Change |
| --- | --- |
| Estado (administration) | New table "Recogida de datos de Siweb": kind, state, last success, progress ("4.000 de 12.000"), in review |
| Calidad y datos | New list "Incidencias de catálogo y stock": SKU, problem in plain Spanish, first and last seen |
| Costes y proveedores | "Sin coste" for a link without a cost, supplier reference, a "Preferido" mark, and "Ya no figura en Siweb" for a removed link |
| Ficha de producto | "Ilimitado" in place of the stock figure |
| Revisión de proveedores | The three new review kinds |

## Connector job

| Command | Effect | Exit code |
| --- | --- | --- |
| `python -m job check` | Compares the ERP with the [expected fields](erp-read-shapes.md). Allowed at any hour. Sends at most 44 requests and stops after 4 minutes 30 seconds; a kind it did not reach keeps its previous result. It never waits for allowance: with fewer than 44 requests free it sends none, changes nothing and logs `CHECK_NOT_RUN reason=budget`. | 0 all match or are accepted, 1 a kind differs or access was rejected, 3 something could not be verified, 4 not run |
| `python -m job check --accept <kind>` | Records the owner's acceptance of a kind whose stored result is `not_verifiable`. Sends no request. Refused for any other result. | 0 recorded, 1 refused |
| `python -m job all` | Collects in the order warehouses, products, variants, movements, lots, supplier costs, purge; skips kinds already complete tonight; continues after a kind fails | 0 complete or partial, 1 any kind failed or is blocked |

Log markers: existing `SYNC_OK`, `SYNC_FAILED`, `QUOTA_DENIED`, `ALLOWLIST_REFUSED`; new `CHECK_OK`, `CHECK_DIFFERS kind= field=`, `SYNC_BLOCKED kind=`. A blocked kind also logs `SYNC_FAILED reason=check_required`, so the existing alert fires. `reason` is always one of the fixed codes of `sync_status`; exception text is never logged, because it can contain ERP data.

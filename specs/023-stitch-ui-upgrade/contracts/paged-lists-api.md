# API contract: paged lists and product search

Shapes are in the [data model](../data-model.md). Schemas are added to `packages/contracts/dto` first, registered in the contract matrix, and the baseline is refreshed.

## Common rules

- Query: `q`, `sort`, `order`, `page`, `page_size`, `version` and the filters of the list. Unknown sort or filter values: 422 `request_invalid`.
- Roles: the same check as the read being extended. A sort key hidden from the role: 403 `role_not_allowed`.
- Products are named by SKU; no ERP id, note, customer contact field or hidden amount is returned.
- The gateway validates shape and forwards; it neither sorts nor adds amounts.
- All are reads: no state changes and no Siweb request.

## New endpoints

| Gateway | Service | Schema |
|---|---|---|
| `GET /api/dashboard/risk/page` | inventory `GET /risk/page` | `risk_page.v1` (adds counts by severity; follows all the Panel filters, while `/risk` keeps only the warehouse) |
| `GET /api/costs/page` | procurement `GET /costs/page` | `cost_page.v1` |
| `GET /api/cost-writes/page` | procurement `GET /cost-writes/page` | `cost_write_page.v1` |
| `GET /api/suppliers/page` | procurement `GET /suppliers/page` | `supplier_page.v1` |
| `GET /api/suppliers/{id}/links/page` | procurement, same path | `supplier_link_page.v1` |
| `GET /api/suppliers/review-items/page` | procurement, same path | `supplier_review_page.v1` |
| `GET /api/proposals/{id}/lines` | procurement, same path | `proposal_line_page.v1` (adds line count per supplier) |
| `GET /api/scenarios/{id}/lines` | procurement, same path | `scenario_line_page.v1` |
| `GET /api/dashboard/skus/{sku}/demand` | inventory `GET /dashboard/skus/{sku}/demand` | `sku_demand.v1`: the `demand-trend` shape for one product |
| `GET /api/products/search` | inventory `GET /products/search` | `product_search.v1`: `total`, `products[{sku, name}]` |

Literal paths are declared before the ones with a parameter, so that `page` is not read as an id.

### Service sort keys and filters

| List | `sort` | Filters |
|---|---|---|
| `/risk/page` | `sku`, `name`, `severity`, `available`, `expiry` | `type`, `severity`, `warehouse_id`, `category`, `family`, `supplier_id` |
| `/dashboard/drilldown` | `sku`, `name`, `figure` | as today |
| `/review` | `sku`, `reason`, `quantity`, `created` | `reason` |
| `/sync-issues` | `sku`, `kind`, `code`, `first_seen`, `last_seen` | `kind` |
| `/quality/portfolio/products` | `sku` | as today |
| `/costs/page` | `sku`, `name`, `supplier`, `cost`, `status`, `verified` | `supplier_id`, `status` |
| `/cost-writes/page` | `sku`, `supplier`, `value`, `status`, `created` | `status` |
| `/suppliers/page` | `name`, `status`, `classification` | `status`, `classification` |
| `/suppliers/{id}/links/page` | `sku`, `name`, `cost`, `verified` | `source` |
| `/suppliers/review-items/page` | `kind`, `created` | `kind`, `status` (default `open`) |
| `/proposals/{id}/lines` | `sku`, `name`, `qty`, `unit_cost`, `total`, `risk` | `supplier_id`, `risk`, `modified`, `sku` (exact) |
| `/scenarios/{id}/lines` | `sku`, `name`, `qty`, `unit_cost`, `total` | `supplier_id` |
| `/special-orders` | `registered`, `needed`, `state` | as today; `q` accepts one character, as before |
| quarantine | `row`, `reason` | `reason` |
| access audit, policy history | `time` | as today |
| local load review | `reason` | `reason` |
| local load differences | `sku`, `reason` | `reason` |

## Extended endpoints (optional additions)

| Gateway | Addition |
|---|---|
| `GET /api/dashboard/drilldown` | `q`, `version`; `page_info` |
| `GET /api/data-quality/sync-issues` | `q`, `kind`, `sort`, `order`, `version`; `page_info` |
| `GET /api/data-quality/import-errors` | paged when `page` is present; `page_info` |
| `GET /api/quality/portfolio/products` | `q`, `order`, `version`; `page_info` |
| `GET /api/special-orders` | `sort`, `order`, `page_size`, `version`; `page_info` |
| `GET /api/imports/{dataset_id}/quarantine` | paged when `page` is present; `page_info` |
| `GET /api/admin/audit` | paged when `page` is present; `page_info`; the cursor form stays |
| `GET /api/policy-audit` | `page_size`; `page_info`; `reachable`: the last page that can be opened |
| `GET /api/local-load/review`, `/differences` | paged when `page` is present; local environment only, as today |
| `GET /api/dashboard/overview` | `risks=none` leaves out the full alert list |
| `GET /api/proposals/{id}`, `PUT .../lines/{line_id}`, `GET /api/scenarios/{id}` | `lines=none` leaves out the lines; totals and supplier groups stay |
| `GET /api/policy-console` | `section=purchasing`, `demand` or `forecast`; Stock de seguridad already loads its own data |

Endpoints that use `limit` and `offset` today keep them and answer as before; when `page` is present they use `page` and `page_size` and add `page_info`.

The dashboard reads accept ranges of 7 to 1,096 days (before, 730). `demand-trend` returns the same shape.

## Service-to-service

`GET /policy-audit` of inventory, procurement and forecast: `limit` up to 5,000 and a new `total`.

## Checks

- Contract tests for each schema, with and without the optional additions.
- `test_gateway_matrix.py` covers the new endpoints.
- For each list: a role without cost access gets no amount, no cost sort and no order that follows an amount hidden from it.

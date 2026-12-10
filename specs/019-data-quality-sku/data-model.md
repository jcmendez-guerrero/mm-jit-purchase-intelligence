# Data Model: SKU on Data-Quality Review Items

No table or migration changes. The list is read from existing inventory tables; this file describes the answer's shape.

## Review list

| Field | Type | Rules |
|-------|------|-------|
| `count` | integer ≥ 0 | Equals the number of `items` |
| `items` | array of Review item | Ordered by `id`; may be empty |

## Review item

Source: an open quarantined row of `stock_movements` (quarantined and with no row in `review_decisions`), plus its SKU from `variants`.

| Field | Type | Source | Rules |
|-------|------|--------|-------|
| `id` | integer | `stock_movements.external_id` | Required; used by the resolve route |
| `variant_id` | integer | `stock_movements.variant_id` | Optional; service-to-service only; removed by the gateway, never reaches the browser |
| `sku` | string (1–60) or null | `variants.sku`, trimmed | **Required**; null when the variant is missing from the catalogue or its SKU is NULL or blank |
| `reason` | string (0–40) | `stock_movements.reason` | Required, may be empty (shown as "—"); the movement reason code from import, not a free-text note |
| `quantity` | integer | `stock_movements.quantity` | Required; may be negative |
| `created_at` | string | `stock_movements.created_at_raw` | Required; the original timestamp string, unparsed |
| `codes` | array of string | `stock_movements.quarantine_codes`, split on `,` | Required; may be empty; each code is a non-empty string |

No other properties are allowed.

## State

An item leaves the list when a buyer or admin decides it (`release` → inventory `confirm`, or `ignore`); the decision route is unchanged. A re-sync never brings a decided item back.

## SKU resolution (`skus_of`)

Input: internal ids. Output: map from id to trimmed SKU, **leaving out** ids with no catalogue row, a NULL SKU or a blank SKU, so a lookup gives null for all three. This is one query per call.

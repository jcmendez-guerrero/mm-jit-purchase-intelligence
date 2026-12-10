# Contract: `data_quality_review.v1`

New DTO schema at `packages/contracts/dto/data_quality_review.v1.schema.json`. Owner: inventory-service. Consumers: api-bff, web. Matrix status: draft (registered by Agent 00, research R5).

Served by:

- inventory `GET /review` (service identity, any role): the full document, including `variant_id`.
- gateway `GET /api/data-quality/import-errors` (viewer, buyer, approver, admin): the same document with every `variant_id` removed by the gateway's scrub middleware.

## Schema (to be committed as written, before any code change)

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "mmi/dto/data_quality_review.v1",
  "title": "DataQualityReview",
  "description": "Open data-quality review items: movements quarantined at import, waiting for a buyer decision (feature 019, MMI-13). People see the SKU; variant_id is service-to-service only and is removed by the gateway.",
  "type": "object",
  "additionalProperties": false,
  "required": ["count", "items"],
  "properties": {
    "count": { "type": "integer", "minimum": 0 },
    "items": { "type": "array", "items": { "$ref": "#/$defs/ReviewItem" } }
  },
  "$defs": {
    "ReviewItem": {
      "type": "object",
      "additionalProperties": false,
      "required": ["id", "sku", "reason", "quantity", "created_at", "codes"],
      "properties": {
        "id": { "type": "integer" },
        "variant_id": { "type": "integer" },
        "sku": { "type": ["string", "null"], "minLength": 1, "maxLength": 60 },
        "reason": { "type": "string", "minLength": 1, "maxLength": 40 },
        "quantity": { "type": "integer" },
        "created_at": { "type": "string", "minLength": 1, "maxLength": 40 },
        "codes": { "type": "array", "items": { "type": "string", "minLength": 1 } }
      }
    }
  }
}
```

## Compatibility

- New schema, so there is no earlier version to stay compatible with. The baseline copy is added with `packages/contracts/tools/update_baseline.py`.
- The inventory answer already has this shape apart from the SKU fix (R2), so the producer changes no field name.
- **The web consumer changes**: `movement_reason_raw` becomes `reason`, and `anomaly_codes` becomes `codes` (R4).
- The resolve route `POST /api/data-quality/import-errors/{error_id}/resolve` is unchanged and not part of this schema.

## Contract tests (`packages/contracts/tests/test_data_quality_review_schema.py`)

| Case | Expected |
|------|----------|
| Item with a SKU string | valid |
| Item with `sku: null` | valid |
| Item without `sku` | invalid |
| Item with `sku: ""` | invalid |
| Item without `variant_id` (browser shape) | valid |
| Item with an unknown extra field (e.g. `movement_reason_raw`) | invalid |
| `{count: 0, items: []}` | valid |

## Service and gateway tests

- inventory (`tests/test_sku_routes.py`): a known synthetic variant returns its exact SKU; variants with a NULL SKU, a blank SKU and no catalogue row each return `sku: null` and are still listed; a locally loaded variant (surrogate id ≥ 9,000,000) returns its SKU; the whole answer validates.
- api-bff: with inventory stubbed to send the full document, `GET /api/data-quality/import-errors` returns it with `sku` kept, no `variant_id` anywhere, and it validates.

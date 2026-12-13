# Quickstart: validate feature 019 (MMI-13)

Synthetic fixtures only; no Siweb host is contacted.

## Prerequisites

- Python 3.12 environments for `packages/contracts`, `services/inventory-service`, `services/api-bff`
- Node for `apps/web` (`npm ci`)

## 1. Contract

```bash
cd packages/contracts && python -m pytest tests/test_data_quality_review_schema.py -q
```

Expected: all cases in [contracts/data-quality-review.md](contracts/data-quality-review.md) pass. In particular, an item without `sku` and an item with `movement_reason_raw` are both rejected.

```bash
python packages/contracts/tools/codegen.py
```

Expected: the generated Python and TypeScript types for `DataQualityReview` appear, and a second run changes nothing.

## 2. Inventory service

```bash
cd services/inventory-service && python -m pytest tests/test_sku_routes.py tests/test_api.py -q
```

Expected: the known variant returns its exact SKU. NULL-SKU, blank-SKU and missing-catalogue items are listed with `sku: null`, and the answer validates against the schema. The risk tests still pass after the `skus_of` change.

## 3. Gateway

```bash
cd services/api-bff && python -m pytest tests -q -k "import_errors or variant_id"
```

Expected: `GET /api/data-quality/import-errors` keeps `sku`, has no `variant_id` at any depth, and validates.

## 4. Web

```bash
cd apps/web && npm run test -- QualityScreen no-variant-id-display
```

```bash
cd apps/web && npx playwright test quality-review-sources
```

Expected: the review list shows the SKU (or "sin SKU"), the reason column shows the movement reason, and code chips render from `codes`. The variant-id display baseline stays `{}`.

## 5. Release gates

```bash
cd scripts && python -m gates run
```

Expected: pass, with `data_quality_review` v1 known in the matrix (entry added through Agent 00).

## Done when (Jira MMI-13)

The JSON Schema and contract tests include `sku`; a row for a known variant returns its SKU; steps 1–5 pass.

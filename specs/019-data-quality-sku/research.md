# Research: SKU on Data-Quality Review Items

All Technical Context items were known from the code; no NEEDS CLARIFICATION remained. Findings below come from reading the current tree on 2026-12-10.

## R1. Which answer does the contract describe?

- **Finding**: The browser calls `GET /api/data-quality/import-errors`; the gateway (`services/api-bff/src/routes/api.py`) forwards to inventory `GET /review` and returns the body. A global middleware (`scrub.without_variant_ids`) removes `variant_id` at any depth from every JSON answer. Inventory sends `{count, items: [{id, variant_id, sku, reason, quantity, created_at, codes}]}`. The ticket names the connector's `import_errors` table, but this list is read from inventory's quarantined `stock_movements`.
- **Decision**: One schema, `data_quality_review.v1`, owned by inventory-service, consumers api-bff and web. It describes the inventory answer: `variant_id` is an optional integer (service-to-service only), `sku` is required and nullable. The browser's answer is the same document without `variant_id`, so it validates against the same schema.
- **Rationale**: A single source of truth that both the producer test and the gateway test can check. It follows how `anomaly_flag.v1` is owned by inventory with gateway and web as consumers.
- **Alternatives considered**: Two schemas, one for the service and one for the browser, rejected as duplication for one field. A browser-only schema with `additionalProperties: false` was rejected because the producer's answer would fail it.

## R2. Null SKU is not null today

- **Finding**: `skus_of` (`services/inventory-service/src/skus.py`) builds `{id: str(r.sku).strip()}` for every row. A NULL `variants.sku` (the column is nullable) becomes `"None"`, and a blank one becomes `""`. A variant missing from the catalogue is absent, so `.get()` gives `None`. Only that last case meets FR-001.
- **Decision**: `skus_of` leaves out rows whose SKU is NULL or blank after trimming. Every caller then gets `None` for "no SKU". The other caller, `risk/daily.py`, already turns a missing key into `""`, so its output only changes for NULL SKUs, from `"None"` to `""`, which is the correct "no SKU" there.
- **Rationale**: Fixes the root cause once in the shared helper, as the repo rules ask, instead of patching the route.
- **Alternatives considered**: Normalising only in `review_list`, rejected because it leaves `"None"` in the risk rows.

## R3. One lookup per list

- **Finding**: `review_list` calls `skus_of(conn, [i.variant_id])` once per item, which is one query per item.
- **Decision**: Call `skus_of` once with every item's `variant_id`, then look each one up.
- **Rationale**: Same result, one query; matches `risk/daily.py`.

## R4. The web screen and the service disagree on field names

- **Finding**: `ImportErrorItem` in `apps/web/src/api/client.ts` declares `movement_reason_raw` and `anomaly_codes`, and `QualityScreen.tsx` reads them. Inventory sends `reason` and `codes`, plus `quantity`, which the web ignores. The unit and e2e mocks use the web's names, so the tests pass while the real stack shows "—" in the reason column and no code chips.
- **Decision**: The contract uses the producer's names (`reason`, `codes`, `quantity`, `created_at`). The web type is replaced by the generated type (or aligned with it), the two columns read `reason` and `codes`, and the mocks are updated. The screen does not start showing `quantity` in this feature.
- **Rationale**: The owner service defines the contract (rule 9). Renaming in the service would touch the producer, its tests and the gateway for no gain.
- **Alternatives considered**: Renaming the service fields to the web's names, rejected because more code moves. Leaving the mismatch, rejected because publishing a contract the only consumer doesn't follow defeats SC-002.
- **Note**: This goes slightly beyond the ticket's text ("add `sku`"), but it is the same list and the same contract. It is recorded in the spec as FR-008.

## R5. Versioning, baseline and matrix

- **Finding**: ADR-021 lets a v1 change only add optional properties. The contracts gate compares top-level `required` against `packages/contracts/baseline`. Agent 00's review of PR 29 made `sku` optional in the existing scenario v1 schemas for that reason. The matrix has `GET /api/data-quality/import-errors` as an `endpoint` entry (owner agent-00, draft) with no schema, and DTO entries carry `schema_path`.
- **Decision**: This is a **new** schema with no baseline, so `sku` can be required (nullable) in the items from the start. Add the baseline copy with `tools/update_baseline.py`. Ask Agent 00 to add a `dto` entry `data_quality_review` (version 1, `schema_path: dto/data_quality_review.v1.schema.json`, owner inventory-service, consumers api-bff and web, status draft) and to decide whether the endpoint entry should reference it. Run `python -m gates run` before the PR.
- **Rationale**: Required-from-birth avoids the v1 compatibility problem the scenario schemas had, and consumers never have to tell "unknown" apart from "old service".
- **Alternatives considered**: `sku` optional like the scenario schemas, rejected because there is no older producer to stay compatible with.

## R6. Locally loaded products

- **Finding**: Products loaded from UI exports (feature 004) live in `variants` with a surrogate id in the 9,000,000 range and their SKU.
- **Decision**: No special case is needed: `skus_of` returns their SKU, and the gateway strips the surrogate id like any `variant_id`. One test row covers it.

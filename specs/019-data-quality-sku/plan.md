# Implementation Plan: SKU on Data-Quality Review Items

**Branch**: `claude/festive-volhard-89fd7c` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/019-data-quality-sku/spec.md` (Jira MMI-13)

## Summary

The review list (`GET /review` in inventory, `GET /api/data-quality/import-errors` at the gateway) already sends `sku`, and the gateway already strips `variant_id`. This feature makes that a published contract and fixes three gaps found while planning:

1. **No contract.** Add `dto/data_quality_review.v1.schema.json` (owner inventory-service), regenerate types, register it in the matrix via Agent 00 (research R1, R5).
2. **SKU is not really nullable.** `skus_of` returns `"None"` for a NULL catalogue SKU and `""` for a blank one, so FR-001's null never happens. Fix it once in `skus_of` and batch the lookup to one query per list (R2, R3).
3. **The web screen reads field names the service never sends.** `QualityScreen.tsx` reads `movement_reason_raw` and `anomaly_codes`, but inventory sends `reason` and `codes`, so in the real stack the reason column shows "—" and no codes appear. The e2e mocks use the web's names, which hid this. The contract uses the service's names, and the screen, the web type and the mocks follow (R4).

Order: schema, contract tests, inventory fix and tests, gateway pass-through test, web type/screen/mocks, matrix, gates.

## Technical Context

**Language/Version**: Python 3.12 (inventory-service, api-bff, contracts); TypeScript/React (apps/web)

**Primary Dependencies**: FastAPI, SQLAlchemy Core, `jsonschema` in contract tests, datamodel-code-generator and json-schema-to-typescript via `packages/contracts/tools/codegen.py`; no new dependency

**Storage**: Existing inventory tables (`stock_movements`, `review_decisions`, `variants.sku`); no migration

**Testing**: pytest (contracts, inventory-service, api-bff), Vitest and Playwright (web), `python -m gates run` from `scripts/`

**Target Platform**: Existing Azure Container Apps services; no infrastructure change

**Project Type**: Multi-service web application (gateway + domain services + web app)

**Performance Goals**: One SKU query per list read, not one per item (today it is one per item)

**Constraints**: Contract-first (rule 9, ADR-021); the gateway does no resolution and no arithmetic (ADR-023); no Siweb request; synthetic fixtures only; es-ES strings from the catalogue; free-text notes never shown (rule 7)

**Scale/Scope**: About 2,000 active SKUs; the review list holds tens to a few hundred items; 1 schema, 1 helper, 1 route, 1 screen (2 places plus 2 columns)

## Constitution Check

*GATE: passes before research and after design.*

| Principle | Result |
|-----------|--------|
| I. Least-privilege integrations | Pass: no ERP request and no write; the SKU comes from the local synced catalogue |
| II. Privacy and synthetic data | Pass: SKU is catalogue data. `reason` is the movement's reason code (max 40 characters, set at import), not a free-text note. Tests use `packages/testing` fixtures |
| III. Explainable, human-controlled purchasing | Pass: only names products in the review list; the release/ignore decision is unchanged |
| IV. Contract-first boundaries | Pass: the schema lands first, generated types follow, and Agent 00 registers the matrix entry (R5) |
| V. Testable, observable, cost-bounded | Pass: contract, API, gateway and web tests listed; no new infrastructure or cost |

No violations; Complexity Tracking is empty.

**Post-design re-check (after Phase 1)**: still passes. The design adds one schema and changes one helper, one route and one screen. Nothing changes who may decide, what is stored, or what reaches the ERP.

## Project Structure

### Documentation (this feature)

```text
specs/019-data-quality-sku/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/data-quality-review.md
├── checklists/requirements.md
└── tasks.md            # created by /speckit-tasks
```

### Source Code (files this feature touches)

```text
packages/contracts/
├── dto/data_quality_review.v1.schema.json        # new (R1)
├── baseline/dto/data_quality_review.v1.schema.json  # via tools/update_baseline.py
├── python/mmi_models/dto/                        # regenerated
└── tests/test_data_quality_review_schema.py      # valid, null sku, missing sku, extra field, empty list
docs/architecture/integration/contract-matrix.json   # dto entry, via Agent 00 (R5)
services/inventory-service/
├── src/skus.py                                   # skus_of: skip NULL/blank SKUs (R2)
├── src/api/routes.py                             # review_list: one batched lookup (R3)
└── tests/test_sku_routes.py                      # exact SKU, null SKU, schema-valid; strengthens the key-only test
services/api-bff/tests/                           # import-errors pass-through: sku kept, variant_id gone, schema-valid
apps/web/
├── src/api/generated/                            # regenerated types
├── src/api/client.ts                             # ImportErrorItem matches the contract (R4)
├── src/features/quality/QualityScreen.tsx        # reason / codes columns read the contract names
└── tests/unit/QualityScreen.test.tsx, tests/e2e/{quality-review-sources,responsive,forms-feedback,states}.spec.ts  # mocks
```

**Structure Decision**: Existing layout. The only behaviour change in a service is in `skus_of` and `review_list`. Everything else is the schema, types, tests and the screen's field names.

## Complexity Tracking

None.

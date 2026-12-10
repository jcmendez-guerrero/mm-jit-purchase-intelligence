# Tasks: SKU on Data-Quality Review Items (MMI-13)

**Input**: Design documents from `specs/019-data-quality-sku/` (plan.md, spec.md, research.md, data-model.md, contracts/data-quality-review.md, quickstart.md)

**Tests**: Requested. FR-004 asks for tests, and AGENTS.md requires tests before implementation within a story. Synthetic data only; no Siweb host.

**Format**: `- [ ] [ID] [P?] [Story] Description`. [P] = different files, no dependency on an unfinished task.

## Phase 1: Setup

- [X] T001 Run the current suites to record a green starting point: `python -m pytest -q` in `packages/contracts`, `services/inventory-service`, `services/api-bff`, and `npm run test` in `apps/web`. Note any already-failing test in this file before changing code.

---

## Phase 2: Foundational (contract first; blocks US1 and US2)

- [X] T002 Write the contract tests in `packages/contracts/tests/test_data_quality_review_schema.py`, following `test_override_terms_view.py` (load the schema with `Path(__file__).resolve().parents[1] / "dto" / ...`, `jsonschema.Draft202012Validator`). Use synthetic SKUs such as `SYN-001`. Cover every row of the table in `contracts/data-quality-review.md`: SKU string valid; `sku: null` valid; `sku` missing invalid; `sku: ""` invalid; no `variant_id` valid; extra field `movement_reason_raw` invalid; `{count: 0, items: []}` valid. Confirm the tests fail (no schema yet).
- [X] T003 Create `packages/contracts/dto/data_quality_review.v1.schema.json` exactly as written in `specs/019-data-quality-sku/contracts/data-quality-review.md`; T002 passes.
- [X] T004 Run `python packages/contracts/tools/codegen.py` to regenerate `packages/contracts/python/mmi_models/dto/` and `apps/web/src/api/generated/`; commit the generated files and check that a second run changes nothing.
  - Done as: only the Python model was generated (`python/mmi_models/dto/data_quality_review_v1_schema.py`, same options as `codegen.py`). The TypeScript type was added later by T023 (`apps/web/src/api/generated/dto/data_quality_review.v1.schema.d.ts`); most DTOs have one, only the feature-018 schemas do not. The web keeps its hand-written `ImportErrorItem`, aligned with the schema.
- [X] T005 Add the baseline copy `packages/contracts/baseline/dto/data_quality_review.v1.schema.json` with `python packages/contracts/tools/update_baseline.py` (only the new file should change; revert anything else it touches).

**Checkpoint**: the contract exists and is tested; services and web can be checked against it.

---

## Phase 3: User Story 1 — The review list identifies each product by its SKU, by contract (P1) 🎯 MVP

**Goal**: Every review item carries the exact SKU or null, the browser never sees `variant_id`, and the screen shows SKU, reason and codes from the contract's fields.

**Independent Test**: Seed one variant with a SKU and others without one (NULL, blank, absent from the catalogue), quarantine a movement for each, and read the list. The first item has its exact SKU, the rest have `sku: null` and are still listed, and the answer validates against `data_quality_review.v1` (quickstart steps 2–4).

### Tests for User Story 1 (write first, confirm they fail)

- [X] T006 [P] [US1] In `services/inventory-service/tests/test_sku_routes.py`, replace `test_review_items_carry_the_sku` (key-only) with value-level tests, using the insert/`add(..., quarantined=True, codes=...)` pattern from `tests/test_api.py::test_api_variant_detail_and_review_flow`:
  - (a) a variant with SKU `SYN-1` returns exactly `"SYN-1"`;
  - (b) variants with a NULL SKU and with a whitespace-only SKU each return `sku: None` and are listed;
  - (c) a quarantined movement whose variant has no catalogue row returns `sku: None` and is listed;
  - (d) a locally loaded variant with id `9000001` and SKU `SYN-9000001` returns its SKU;
  - (e) the whole `GET /review` answer validates against `packages/contracts/dto/data_quality_review.v1.schema.json` (jsonschema is already a dev dependency);
  - (f) `count == len(items)`.
- [X] T007 [P] [US1] Add a unit test for `skus_of` in `services/inventory-service/tests/test_skus.py` (create if absent): NULL SKU, blank SKU and missing id are absent from the map; `" SYN-2 "` maps to `"SYN-2"`; an empty input list gives `{}`.
- [X] T008 [P] [US1] Add `services/api-bff/tests/test_data_quality_review_route.py`, following the `AsyncMock` + `app.dependency_overrides[get_inventory_client]` pattern in `tests/test_auth_rbac.py::test_bff_aggregation_routes`. Stub `get_review_items` with a full synthetic document (items with `variant_id`, one with `sku: None`). Assert that `GET /api/data-quality/import-errors` returns 200 for a viewer, keeps each `sku`, has no `variant_id` anywhere in the JSON text, and validates against the schema from T003. Clear the overrides in `finally`.
- [X] T009 [P] [US1] Update `apps/web/tests/unit/QualityScreen.test.tsx` so its mock items use the contract fields (`id`, `sku`, `reason`, `quantity`, `created_at`, `codes`), and assert that the reason column shows the `reason` value, a code chip shows each entry of `codes`, and a `sku: null` item shows the `common.no_sku` text. Confirm it fails against the current screen.

### Implementation for User Story 1

- [X] T010 [US1] In `services/inventory-service/src/skus.py`, change `skus_of` to leave out rows whose SKU is NULL or blank after `strip()` (research R2); T007 passes. Re-run `tests/test_risk*` and `tests/test_sku_routes.py::test_every_risk_row_carries_the_sku`: `risk/daily.py` keeps its `""` fallback, so only NULL-SKU risk rows change from `"None"` to `""`.
- [X] T011 [US1] In `services/inventory-service/src/api/routes.py` `review_list`, call `skus_of` once with all items' `variant_id`s and look up each item from that map (research R3); T006 passes.
- [X] T012 [US1] In `apps/web/src/api/client.ts`, align `ImportErrorItem` with the contract: `id: number; sku: string | null; reason: string; quantity: number; created_at: string; codes: string[]`. Re-export the generated `DataQualityReview` item type from `src/api/generated/` if that is the local convention. Drop `movement_reason_raw` and `anomaly_codes`, and fix every TypeScript error this causes.
- [X] T013 [US1] In `apps/web/src/features/quality/QualityScreen.tsx`, make the reason column read `i.reason` (cell and `sortValue`) and the chips read `i.codes`. Leave the SKU cell and the confirmation label as they are (they already use `sku ?? t("common.no_sku")`). T009 passes.
- [X] T014 [P] [US1] Update the e2e mocks to the contract field names (`movement_reason_raw` → `reason`, `anomaly_codes` → `codes`, add `quantity`) in `apps/web/tests/e2e/quality-review-sources.spec.ts`, `responsive.spec.ts`, `forms-feedback.spec.ts` and `states.spec.ts`. Then `grep -rn "movement_reason_raw\|anomaly_codes" apps/web` must return nothing.
- [X] T015 [US1] Run `npm run test` and `npx playwright test quality-review-sources` in `apps/web`. Confirm that `tests/unit/variant-id-display.baseline.json` is still `{}` and `no-variant-id-display.test.tsx` passes.

**Checkpoint**: US1 is complete and demonstrable. Quickstart steps 1–4 pass.

---

## Phase 4: User Story 2 — Integration owners can see and gate the contract (P2)

**Goal**: The contract is registered in the matrix, and the release gates pass.

**Independent Test**: `cd scripts && python -m gates run` passes and lists `data_quality_review` v1.

- [X] T016 [US2] Record the matrix request for Agent 00 in `specs/019-data-quality-sku/agent-00-contract-note.md`. Propose a new `dto` entry: `name: data_quality_review`, `kind: dto`, `version: 1`, `schema_path: dto/data_quality_review.v1.schema.json`, `owner: inventory-service`, `consumers: [api-bff, web]`, `status: draft`. Also ask whether the existing endpoint entry `GET /api/data-quality/import-errors` should reference it (research R5).
- [X] T017 [US2] After Agent 00 approves, add the entry in `docs/architecture/integration/contract-matrix.json`, keeping alphabetical order among `dto` entries (or apply Agent 00's own change if they make it).
- [X] T018 [US2] Run `cd scripts && python -m gates run`; fix any finding in the files above until it passes. Paste the summary line into the PR description.

**Checkpoint**: US2 complete; the contract is gated like every other shared interface.

---

## Phase 5: Polish & Cross-Cutting

- [X] T019 [P] Run all of `specs/019-data-quality-sku/quickstart.md` end to end and tick each step.
- [X] T020 [P] In `specs/012-ux-navigation-localization/evidence/owner-requests.md`, add a status line under request 1: done in `specs/019-data-quality-sku` (MMI-13), with the schema name, the null-SKU fix and the reason/codes field fix. Do this the same way request 3 records spec 015.
- [X] T021 Run `ruff` and `mypy` for `services/inventory-service` and `services/api-bff`, and `npm run lint` and `npm run typecheck` in `apps/web` if those scripts exist. Open the PR with `.github/pull_request_template.md` (data: synthetic only; security: no new exposure, `variant_id` still scrubbed; cost: none; contract impact: new `data_quality_review.v1`, web field rename).
  - Lint, typecheck, ruff and mypy pass. Prettier was not applied: the touched web files were already unformatted on main and CI does not run it. PR opened: jcmendez-guerrero/mm-jit-purchase-intelligence#35.
- [X] T022 Mark completed tasks `[X]` in this file.

---

## Dependencies & Execution Order

- **Setup (T001)** → **Foundational (T002–T005)** → US1 and US2 can then proceed in parallel.
- **US1**: tests T006–T009 first (all [P], different files) → T010 → T011 (needs T010) → T012 → T013 (needs T012) → T014 [P with T012/T013] → T015.
- **US2**: T016 → T017 (waits on Agent 00) → T018. T018 needs T003–T005; it does not need US1.
- **Polish**: after US1 and US2.

### Parallel examples

```text
# After T005, start all US1 tests together:
T006 services/inventory-service/tests/test_sku_routes.py
T007 services/inventory-service/tests/test_skus.py
T008 services/api-bff/tests/test_data_quality_review_route.py
T009 apps/web/tests/unit/QualityScreen.test.tsx

# Service and web implementation can run side by side:
T010–T011 (inventory)   |   T012–T014 (web)

# US2 can start right after T005, alongside US1:
T016 agent-00-contract-note.md
```

## Implementation Strategy

- **MVP = Phases 1–3 (US1).** It meets Jira MMI-13's "Done when": the schema and contract tests include `sku`, and a known variant returns its SKU. It also fixes the null SKU and the reason/codes columns.
- **Then US2.** It waits on Agent 00 for the matrix entry. If Agent 00 is slow, US1 can merge with the schema and baseline in place and the gate passing on everything else. T017 and T018 follow.
- Each task is one small, reviewable change. Commit per task or per checkpoint.

---

## Phase 6: Convergence

- [X] T023 Generate the TypeScript type `apps/web/src/api/generated/dto/data_quality_review.v1.schema.d.ts` from `packages/contracts/dto/data_quality_review.v1.schema.json` (`npx --yes json-schema-to-typescript` with the same input/output layout as `packages/contracts/tools/codegen.py`; keep every other generated file unchanged), and correct the T004 note, since most DTOs do have a generated type, per plan: project structure `apps/web/src/api/generated/` (partial)

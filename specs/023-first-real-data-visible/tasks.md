---
description: "Task list for feature 023: first real data visible in the deployed system"
---

# Tasks: First real data visible in the deployed system

**Input**: Design documents from `specs/023-first-real-data-visible/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Required (FR-013, Constitution V). A test task must fail before its implementation task starts.

**Rules for every task**:

- Synthetic data only. Never contact a real Siweb host from code, tests or CI.
- No resource name, client id, tenant id or log extract in the repository.
- User-facing text only through `apps/web/src/i18n/es-ES.json`.
- Before running tests in a worktree: `export PYTHONPATH=$PWD/packages/testing/src:$PWD/packages/contracts/python`.
- Tasks marked **(owner)** act on the deployed environment. They need the owner's explicit approval at that moment and are never run by an agent on its own.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1 to US4 from spec.md

---

## Phase 1: Setup (contracts and decision record)

- [X] T001 [P] Record research R1, R2 (including what the cost writer and the contacts service need before they are enabled) and R5 as `docs/adr/027-workload-and-service-identity.md` from `docs/adr/template.md`, and list it in `docs/adr/README.md`
- [X] T002 [P] Create `packages/contracts/dto/data_status.v1.schema.json` as defined in `contracts/data-status.md`; regenerate the Python and TypeScript types and refresh `packages/contracts/baseline/` with `packages/contracts/tools/update_baseline.py`
- [X] T003 Register `data_status.v1`, `GET /status/data` (`service_endpoint`, owner inventory-service, consumer api-bff) and `GET /api/data-status` in `docs/architecture/integration/contract-matrix.json`; regenerate `contract-matrix.md` (after T002)

---

## Phase 2: Foundational (identity and verification)

**Purpose**: no story can work in the deployed environment without this phase.

### Tests

- [X] T004 [P] Write `infra/tests/test_workload_identity_wiring.py`: both `infra/bicep/modules/containerApp.bicep` and `containerAppJob.bicep` set `AZURE_CLIENT_ID` from their own `identityId`; every app and job resource in `infra/bicep` is created through one of those modules, so none can bypass it (FR-013); and each identity has only the storage, queue and secret grants listed in the test, so an added grant must be justified there (FR-001)
- [X] T005 [P] Write `packages/contracts/tests/test_preflight.py` with fake clients: each check of research R5 passes and fails on its own; all checks run after one fails; exit codes 0 and 1; `missing_role` when `/whoami` lacks `viewer`; no address, secret or exception text in the output; no request to the ERP address; nothing is checked when `MMI_ENV=dev`
- [X] T006 Extend `infra/tests/test_workload_identity_wiring.py` for the migration jobs: the command runs `alembic upgrade head` and then the preflight with the service's own queue, and `.github/workflows/deploy.yml` runs every migration job before it fails (after T004; same file)

### Implementation

- [X] T007 Add `AZURE_CLIENT_ID` to the container settings in `infra/bicep/modules/containerApp.bicep` and `infra/bicep/modules/containerAppJob.bicep`, read from `identityId` (T004 passes)
- [X] T008 Implement `packages/contracts/python/mmi_common/preflight.py` as defined in `contracts/platform-settings.md`, waiting up to 60 seconds for a called service that is scaled to zero (T005 passes)
- [X] T009 In `infra/bicep/modules/serviceJobs.bicep` run `python -m mmi_common.preflight <queue>` after the migration, with a new optional `preflight` per service in the `serviceJobs` list of `infra/bicep/main.bicep` (empty for the connector and the cost writer; absent for the gateway, which has nothing to verify) (after T007, T008)
- [X] T010 In `.github/workflows/deploy.yml` run all migration jobs, collect the failures and exit 1 at the end naming the failed jobs (T006 passes)

**Checkpoint**: `az bicep build` succeeds and the wiring tests pass.

---

## Phase 3: User Story 1 - Real products and stock appear on the screens (P1) 🎯 MVP

**Goal**: collection reaches the ERP and its result reaches the screens.

**Independent Test**: quickstart section B, steps 3, 5 and 6; in CI, the pipeline tests with the simulated ERP.

### Tests

- [X] T011 [P] [US1] Write `services/siweb-connector/tests/integration/test_reset_movement_position.py`: after the migration the `movements` checkpoint is gone, other checkpoints remain, and reading again stores no duplicate movement (FR-004)
- [X] T012 [P] [US1] Write `scripts/tests/test_start_connector_job.py` with a fake `az` on `PATH`: `check`, `accept <kind>` and `sync` change only the command, keep the image, settings and secret references, and `sync` adds `MMI_IGNORE_NIGHT_WINDOW`; exit 2 on wrong usage; exit 3 and nothing started when an execution is running (FR-006)

### Implementation

- [X] T013 [P] [US1] Add `services/siweb-connector/migrations/versions/0004_reset_movement_position.py`, which deletes the `movements` row of `integration.sync_checkpoints` once (T011 passes)
- [X] T014 [P] [US1] Create `scripts/start-connector-job.sh` as defined in `contracts/platform-settings.md` (T012 passes)
- [X] T015 [US1] Update `docs/runbooks/first-erp-connection.md`: replace both `az containerapp job start` commands with the script, add starting a collection by day, remove the manual database statement of section 6, and explain the preflight messages (after T013, T014)

**Checkpoint**: with Phase 2, the code needed for data to arrive is complete. T032 to T036 prove it.

---

## Phase 4: User Story 2 - Forecasts and proposals are calculated from that data (P1)

**Goal**: services can call each other, and the dashboard survives when one is down.

**Independent Test**: the tests below, then quickstart section B, step 4.

### Tests

- [X] T016 [P] [US2] Extend `packages/contracts/tests/test_user_token.py`: with `MMI_ENTRA_AUDIENCE`, an Entra token is accepted only with that audience and a gateway token only with `api://mmi-<service>`; each is refused with the other's audience; without the setting, behaviour is unchanged
- [X] T017 [US2] Extend `infra/tests/test_workload_identity_wiring.py` (after T006; same file): inventory and forecast receive `MMI_ENTRA_AUDIENCE` from their own parameter, and `.github/workflows/deploy.yml` takes both ids from secrets, not variables
- [X] T018 [P] [US2] Extend `services/inventory-service/tests/test_dashboard_indicators.py`: when the forecast call raises (no token, refused, timeout) the answer is 200, based on actual demand, with its basis label, and `FORECAST_UNAVAILABLE` is logged once without exception text
- [X] T019 [P] [US2] Write `scripts/tests/test_setup_service_identities.py` with a fake `az`: a first run creates two applications (token version 2, role `viewer`, assignment required) and exactly four role assignments; a second run changes nothing; no password is created

### Implementation

- [X] T020 [US2] Use `MMI_ENTRA_AUDIENCE` for the Entra validator only, in `packages/contracts/python/mmi_common/service.py` (T016 passes)
- [X] T021 [US2] Add `inventoryApiClientId` and `forecastApiClientId` to `infra/bicep/main.bicep` and `infra/bicep/main.bicepparam.example`, and pass them from secrets in `.github/workflows/deploy.yml` (T017 passes; after T009, T010)
- [X] T022 [P] [US2] Apply the fallback of `GET /dashboard/summary` to `GET /dashboard/indicators` in `services/inventory-service/src/api/dashboard.py`, and check whether the trend and the export in the same service need it too (T018 passes)
- [X] T023 [P] [US2] Create `scripts/setup-service-identities.sh` following the style of `scripts/setup-bff-signing-key.sh` (T019 passes), and document it in `docs/runbooks/azure-bootstrap.md`

---

## Phase 5: User Story 3 - An empty screen explains itself (P2)

**Goal**: one banner tells never reported, loading, failing and complete apart.

**Independent Test**: serve each of the four states and open the main screens.

### Tests

- [X] T024 [P] [US3] Write `services/inventory-service/tests/test_data_status.py`: every row of the state table in `data-model.md`, including a failed or blocked collection that never succeeded (`failing` with a null `as_of`), the exact 30-hour limit, precedence, `as_of` as the oldest success, any role accepted and an anonymous call refused; validate the answer against `data_status.v1`
- [X] T025 [P] [US3] Write `services/api-bff/tests/test_data_status_route.py`: any office role receives the answer unchanged, an anonymous call is refused, and an unavailable service gives the usual error
- [X] T026 [P] [US3] Write `apps/web/tests/unit/DataStatusBanner.test.tsx`: text for each state (both `failing` texts), no banner for `complete` or on error, link only for `admin`, banner only on marked routes, including `propuestas` and `escenarios` (FR-010); and extend `apps/web/tests/unit/AdminStatusSync.test.tsx` for "no report since" (FR-009)

### Implementation

- [X] T027 [US3] Add `GET /status/data` to `services/inventory-service/src/api/status.py` (T024 passes; after T002)
- [X] T028 [US3] Add `GET /api/data-status` in a new `services/api-bff/src/routes/data_status.py`, register it in `services/api-bff/src/main.py` and update what `services/api-bff/tests/test_gateway_matrix.py` expects (T025 passes; after T003)
- [X] T029 [US3] Add `apps/web/src/app/DataStatusBanner.tsx`, show it in `apps/web/src/app/AppShell.tsx`, mark the ERP-dependent routes in `apps/web/src/app/routes.ts` (`panel`, `calidad`, `propuestas`, `escenarios`, `costes`, `proveedores`), add the call to `apps/web/src/api/client.ts`, the "no report since" notice to `apps/web/src/features/admin/AdminStatusScreen.tsx` and all texts to `apps/web/src/i18n/es-ES.json` (T026 passes; after T028)

---

## Phase 6: User Story 4 - A broken chain is noticed within a day (P2)

**Goal**: failures produce one useful message.

**Independent Test**: the rule tests, then the alert test of quickstart section B, step 8.

- [X] T030 [US4] Extend `infra/tests/test_alert_rules.py`: every `windowSize` belongs to the set Azure accepts; the stale rule filters on 30 hours; no rule names `ContainerJobName_s` without `column_ifexists`; a `worker-failed` rule exists, splits by process and needs 3 failures in one hour; `sync-failed`, `sync-stale` and `worker-failed` are muted for 24 hours without auto-resolve; no rule sends log text
- [X] T031 [US4] Correct and extend the rules in `infra/bicep/modules/alerts.bicep` following research R4 (T030 passes), and describe the new messages in `docs/runbooks/failed-sync.md`

---

## Phase 7: Delivery in the deployed environment (owner)

These tasks prove the stories. Record results in the internal wiki, not here. They complete T085 to T087 of `specs/022-siweb-api-data-extraction/tasks.md`; mark those too.

- [X] T032 [US2] (owner) Run `scripts/setup-service-identities.sh`, store both client ids as GitHub secrets, and set the variable `DEPLOY_ALERTS` to `true` (after T021, T023, T031, T039)
- [ ] T033 [US4] (owner) Run `.github/workflows/deploy.yml` as what-if, review cost and alert settings, then deploy; confirm `PREFLIGHT_OK` for each service except the gateway and that every rule of `infra/bicep/modules/alerts.bicep` exists (after T032). Until T034 passes, expect one `check_required` message a day
- [ ] T034 [US1] (owner) On the day of the deployment if possible, complete Gate 0 (feature 001, T129), then run `scripts/start-connector-job.sh` with `check` and settle each kind following `docs/runbooks/first-erp-connection.md` (after T033)
- [ ] T035 [US1] (owner) Start the first collection with `scripts/start-connector-job.sh` and `sync`, or wait for the night; confirm products and stock on the dashboard (SC-001) and every menu screen without identity errors (SC-004), following `specs/023-first-real-data-visible/quickstart.md` (after T034)
- [ ] T036 [US4] (owner) Cause the agreed failure of the forecast worker, confirm one message in under 2 hours (SC-006) and restore it, following step 8 of `specs/023-first-real-data-visible/quickstart.md` (after T040)

---

## Phase 8: Polish and cross-cutting

- [X] T037 [P] Extend `apps/web/tests/e2e/states.spec.ts` with the four data states, including the accessibility check of the banner, and refresh any affected mock in `apps/web/tests/e2e/ui-helpers.ts`
- [X] T038 [P] Update `docs/architecture/integration/feature-status.json` and its `.md` with feature 023, and link feature 022 to it
- [ ] T039 Run quickstart section A in full, with `python -m gates run` from `scripts/`, and fix what fails; confirm that no real name or identifier is in the change (after all the code included in the delivery)
- [ ] T040 (owner) Follow the first load for 7 nights and record SC-002 and SC-003 in the internal wiki as described in `specs/023-first-real-data-visible/quickstart.md` (after T035)

---

## Dependencies

```text
Phase 1 ─┬─ T002 → T003 → US3
Phase 2 ─┼─ US1 (T011–T015)
         ├─ US2 (T016–T023)      T021 needs T009 and T010 (same files)
         ├─ US3 (T024–T029)      needs T002 and T003, not Phase 2
         └─ US4 (T030–T031)      independent of the other stories
all code → T037–T039 → T032 → T033 → T034 → T035 → T040 → T036
```

- US3 and US4 can be written at the same time as Phase 2 by other people; they touch other files.
- US1 is only visible in the deployed environment after US2 is merged, because the preflight checks access between services.

## Parallel examples

- **Phase 2**: T004 and T005 together, then T007 and T008.
- **US1**: T011 with T012, then T013 with T014.
- **US2**: T016, T018 and T019 together; T022 and T023 together.
- **US3**: T024, T025 and T026 together.

## Implementation strategy

1. **MVP**: Phases 1 and 2, US1, US2 and US4 (T030, T031), then T039 and T032 to T035. This is what puts data on the screens. US2 is included because deploying without it makes the verification fail; US4 because T032 switches the alerts on, and with the present rules that would make the deployment fail.
2. **Second delivery**: US3 with T037. If it is ready in time, include it in the first deployment: the first load is when the banner helps most. T037 and T038 do not hold back the MVP.
3. **Close**: T040, then T036.

## Phase 9: Convergence

- [X] T041 Show the time of the latest attempt of each kind in `apps/web/src/features/admin/AdminStatusScreen.tsx`, with its text in `apps/web/src/i18n/es-ES.json` and a test in `apps/web/tests/unit/AdminStatusSync.test.tsx` per FR-009, US3/AC5 (partial)

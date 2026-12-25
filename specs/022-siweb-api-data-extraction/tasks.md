---
description: "Task list for feature 022: real ERP data for forecasts"
---

# Tasks: Real ERP data for forecasts (Siweb360 documented interface)

**Input**: Design documents from `specs/022-siweb-api-data-extraction/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Required. FR-024 asks for them and AGENTS.md puts tests before implementation within a story. Every test task must fail before its implementation task is done.

**Rules for every task**:

- Synthetic data only. Never call a real Siweb host, and never commit the supplied interface file or a value taken from the ERP.
- Add no path to the reader allowlist and no ERP write.
- User-facing text only through `apps/web/src/i18n/es-ES.json`. No `Decimal`, `float(` or `round(` text in gateway route files (ADR-023).
- In a worktree, set `PYTHONPATH=$PWD/packages/testing/src:$PWD/packages/contracts/python` before running tests.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1–US5 from spec.md

---

## Phase 1: Setup (contracts and decision records)

**Purpose**: register interface changes before any code (Constitution IV, Agent 00 procedure in `docs/architecture/integration/README.md`).

- [X] T001 [P] Write ADR-026 "Event payload storage" in `docs/adr/026-event-payload-storage.md` from research R7 (one private `event-payloads` container, its readers and writers, 30-day expiry, checksum, rejected alternatives, cost) and add it to `docs/adr/README.md`
- [X] T002 [P] Amend `docs/adr/005-siweb-rate-budget.md` from research R8: hourly runs in the night window, stored 60-minute allowance, 15-minute maximum wait, 2,500 requests per night, and the split 450 / 50 required before the cost writer is switched on
- [X] T003 [P] Create `packages/contracts/events/siweb.sync.status.v1.schema.json` from `contracts/events.md`: six kinds, states and reasons of `data-model.md`, at most 500 issues per event, `part` and `parts`, no additional properties
- [X] T004 [P] Extend `packages/contracts/events/siweb.sync.completed.v1.schema.json` with the optional properties the stored document already carries (`records`, `window`, `quarantined`) and the new `variant_details` and `products_read`; add nothing to `required`
- [X] T005 Register in `docs/architecture/integration/contract-matrix.json` every interface of `contracts/events.md` and `contracts/api-and-job.md`: both events; `GET /sync-issues` and `GET /api/data-quality/sync-issues`; `GET /status/sources` and `GET /api/admin/status`; `GET /export/stock`; `GET /receipts`; `dashboard_sku` with `GET /dashboard/skus/{sku}` and `GET /api/dashboard/skus/{sku}`; `GET /costs` and `GET /api/costs`; the new kinds of `GET /api/suppliers/review-items`. Update or add their schemas in `packages/contracts/` with a compatibility test each in `packages/contracts/tests/`; regenerate `contract-matrix.md`, the models in `packages/contracts/python/mmi_models/` and the baseline (`packages/contracts/tools/update_baseline.py`)
- [X] T006 Run `python -m gates run --gate contracts` from `scripts/` and fix any failure caused by T003–T005

**Checkpoint**: contracts registered; code work can start.

---

## Phase 2: Foundational (data crosses services; documented fields)

**Purpose**: FR-026, and the field table and simulated ERP that every story tests against.

**⚠️ CRITICAL**: no user story can start until this phase is complete.

### Tests (write first, must fail)

- [X] T007 [P] Test the shared store in `packages/contracts/tests/test_blobs.py` (Azurite, as in `test_azurite_bus.py`): file and blob round trips; `put` rejects a name that escapes the store; `get` rejects another account or container; with `MMI_ENV` other than `dev` and neither `MMI_BLOB_ROOT` nor `MMI_BLOB_ACCOUNT_URL`, the factory raises an error naming the settings
- [X] T008 [P] Extend `packages/contracts/tests/test_dispatch.py`: a missing blob or foreign address goes to poison; a network, permission or throttling error abandons the message for retry, logs no `POISON_MESSAGE` and leaves no inbox row; a data event 5 days old is processed and one 7 days old goes to poison; a cost write request keeps its 1-hour limit; `packages/contracts/tests/test_azurite_bus.py` shows that sent and poisoned messages have no expiry
- [X] T009 [P] Extend `infra/tests/test_storage_policy.py` and `infra/tests/test_cost_guardrails.py`: `event-payloads` is private, expires after 30 days and is allowed by the guardrails; raw payloads still have the connector as only writer; every worker, API and job that uses payloads receives both settings
- [X] T010 [P] Extend `packages/testing/tests/test_siweb_mock.py`: every list and detail answer has the fields and types in `contracts/erp-read-shapes.md`; the dataset includes a service, an unlimited variant, two warehouses with three lots, a level without lot or expiry, two lots with one code and different expiry dates, and a non-numeric `reference_id`; brand, category and allocated stock are present

### Implementation: payload storage

- [X] T011 Create `packages/contracts/python/mmi_common/blobs.py` with a file store, a managed-identity store and `blobs_from_env()`, per `contracts/events.md` ("Payload storage"); add a typed error for "missing or foreign" and let other storage errors pass through
- [X] T012 Change `consume_queue` in `packages/contracts/python/mmi_common/dispatch.py` to poison only on that typed error or an invalid message, and abandon on any other read error; in `packages/contracts/python/mmi_common/bus.py`, accept the data events of `contracts/events.md` ("Message age") for 6 days and send every message and poison message with `time_to_live=-1`
- [X] T013 [P] Use `blobs_from_env()` in inventory-service `src/worker.py` and `src/main.py`; delete `LocalBlobWriter` from `src/demand/publisher.py` and the file `src/projections/blob.py`; move their tests in `services/inventory-service/tests/` (including `conftest.py` and `test_azurite_reader.py`) to the shared store
- [X] T014 [P] Use `blobs_from_env()` in forecast-service `src/worker.py`, `src/job.py` and `src/main.py`; delete `FileBlobs` and `LocalBlobWriter` (`src/runs/sources.py`); update `services/forecast-service/tests/test_worker.py`
- [X] T015 [P] Use `blobs_from_env()` in procurement-service `src/worker.py` and `src/main.py`; delete `FileBlobs` and `src/proposals/blob_store.py`; add `azure-storage-blob>=12.19` to `services/procurement-service/pyproject.toml`; update `test_blob_store.py`, `test_consumer.py` and `test_worker_fx.py` in its `tests/`
- [X] T016 [P] Use `blobs_from_env()` in siweb-cost-writer `src/job.py` and `src/writer/consumer.py`; delete its two file classes; add `azure-storage-blob>=12.19` to `services/siweb-cost-writer/pyproject.toml`; update `test_job.py` and `test_write_flow.py`. Its ERP write behaviour and its deployment switch do not change
- [X] T017 Add a content hash to payload names in `services/inventory-service/src/demand/publisher.py`, with a test in `services/inventory-service/tests/test_pipeline.py` that two different payloads of one day are both readable; check the other publishers in `services/*/src` for names reused with different content and fix them the same way
- [X] T018 Add the `event-payloads` container, 30-day lifecycle rule and role assignments (inventory, forecast, procurement; the cost writer only when deployed) to `infra/bicep/modules/storage.bicep`; wire identities and `MMI_BLOB_ACCOUNT_URL` / `MMI_EVENT_CONTAINER` in `infra/bicep/main.bicep` and `infra/bicep/modules/costWriter.bicep`; allow the container in `infra/bicep/guardrails.json`

### Implementation: documented fields

- [X] T019 Create `services/siweb-connector/src/contract/shapes.py`: `SHAPES_VERSION = "1"` and one table of required and optional fields per kind, exactly as in `contracts/erp-read-shapes.md`
- [X] T020 Add `services/siweb-connector/tests/contract/test_mock_matches_shapes.py`: every mock answer satisfies `src/contract/shapes.py`. Written before the conversion: it must fail until the last task of this block
- [X] T021 Add product type, brand, unlimited stock, reserved and allocated quantities and text `reference_id` to `packages/testing/src/generator/dataset.py`, and fill the same fields in `packages/testing/src/export_loader/to_mock.py`; update `packages/testing/tests/test_generator.py` and `packages/testing/tests/export_loader/test_to_mock.py`
- [X] T022 Convert the dataset to the documented shapes in `packages/testing/src/siweb_mock/app.py` and `suppliers.py`: products, variants, variant detail with `stock_levels` and tax rates, `/stock` as an object, `/lots` without quantity, product suppliers, movements

**Checkpoint**: payloads travel through blob storage and the simulated ERP answers as documented. Connector and inventory tests that relied on the old shapes now fail; US1 to US3 fix them.

---

## Phase 3: User Story 1 - Stock, lots and catalogue arrive complete and correct (Priority: P1) 🎯 MVP

**Goal**: every active product has its real stock by warehouse, lot and expiry; services and unlimited stock are recognised.

**Independent Test**: collect from the simulated ERP and compare stored catalogue and stock with its source (SC-001, SC-004).

### Tests for User Story 1 (write first, must fail)

- [X] T023 [P] [US1] Extend `services/siweb-connector/tests/integration/test_per_item_and_relay.py`: one detail request per variant; three lots in two warehouses; level without lot or expiry kept; empty levels with zero total emit the marker; the list is read once per cycle, also when the cycle takes several runs; empty levels with a positive total, or a level without quantity, emit nothing for the variant and record `unusable_stock_detail`; a 404 records `detail_not_found` and the cycle continues
- [X] T024 [P] [US1] Extend `services/siweb-connector/tests/integration/test_snapshot_and_job.py` and `tests/contract/test_minimisation.py`: a partial list is never announced; stored payloads hold only the fields of the shapes table, so no `supplier_cif`, `notes`, `description` or `attributes`
- [X] T025 [P] [US1] Extend `services/inventory-service/tests/test_projections.py`: product type, unit, brand and allocated stock stored, and category stored as `family`; an absent allocated figure stays null; an absent unit, brand or pack size keeps the stored value; unlimited variant has no snapshot; missing total writes no snapshot and opens `missing_stock`; negative stock is kept and flagged; lots replaced only when detail arrives; `stock_mismatch` is hidden after the first difference, listed after the second consecutive one, and closed by a match
- [X] T026 [P] [US1] Extend `services/inventory-service/tests/test_service_items.py`: service status follows the product type whichever of product or variant arrives first
- [X] T027 [P] [US1] Add `services/inventory-service/tests/test_unlimited_stock.py`: an unlimited variant, also one with older snapshots, is absent from stock export, risks, coverage, stockouts and censoring, and the SKU detail says it is unlimited; a variant with an older snapshot exports that figure with `as_of`, and one without any is left out instead of reported as 0
- [X] T028 [P] [US1] Add `services/siweb-connector/tests/integration/test_status_event.py`: each job run, also a failed one, publishes a valid `siweb.sync.status.v1` with six kinds; 1,201 issues give three parts and none is lost; no name, price or free text is present
- [X] T029 [P] [US1] Add `services/inventory-service/tests/test_sync_issues.py`: an older event is ignored; parts of one run are all kept, in any order; each of the three ways of resolving in `data-model.md`, including a deleted item and a record without identifier; an unconfirmed `stock_mismatch` is not listed; issues are listed by SKU without variant ids, with paging and role checks
- [X] T030 [P] [US1] Extend `services/api-bff/tests/test_data_quality_review_route.py` and `test_no_variant_id_at_browser.py` for the new route
- [X] T031 [P] [US1] Extend `apps/web/tests/unit/QualityScreen.test.tsx`: issue list, empty list and loading error

### Implementation for User Story 1

- [X] T032 [US1] Write migration `services/inventory-service/migrations/versions/0012_erp_documented_fields.py` and the matching `src/db/tables.py` from `data-model.md`: product, variant and snapshot columns, `stock_movements.reference_id` to String(60), `sync_status`, `sync_issues`; the downgrade empties non-numeric identifiers and says so
- [X] T033 [US1] Update `services/siweb-connector/src/mapping/normalise.py` and `mapping/quality.py`: map the documented catalogue and stock-level fields, keep only fields in the shapes table, reject fractional quantities as bad records
- [X] T034 [US1] Change kind `lots` in `services/siweb-connector/src/sync/per_item.py` to `GET /variants/{id}`, emit the records of `contracts/events.md`, list the items once per cycle and keep them in the checkpoint, skip and record a 404, and replace the fixed zero in `counts_errors` with the real count
- [X] T035 [US1] Write bad records of the snapshot and per-item kinds to `import_errors` in `services/siweb-connector/src/sync/snapshot.py` and `per_item.py`, with code and identifier only
- [X] T036 [US1] Update `services/inventory-service/src/projections/apply.py` (`_products`, `_variants`, `_lot_row`, `_lots`, `_warehouse_snapshots`) for the rules tested in T025 and T026; open and resolve `sync_issues` there
- [X] T037 [US1] Exclude unlimited variants in `services/inventory-service/src/risk/daily.py`, `src/dashboard/kpis.py`, `src/dashboard/sku.py` and `src/demand/rebuild.py`, the way services are excluded
- [X] T038 [US1] Change `GET /export/stock` in `services/inventory-service/src/api/routes.py` to each variant's own latest snapshot with `as_of`, leaving out unlimited and never-measured variants; check the answer against its registered schema, and extend `services/procurement-service/tests/test_inputs.py` to show that a left-out variant gets no proposal line
- [X] T039 [US1] Return `is_infinite_stock` from `GET /dashboard/skus/{sku}` (checked against `dashboard_sku`) and show "Ilimitado" for an unlimited variant in `apps/web/src/features/dashboard/SkuDetailPage.tsx`, `ProductDetail.tsx` and `apps/web/src/i18n/es-ES.json`, with a unit test in `apps/web/tests/unit/`
- [X] T040 [US1] Publish the status event, in parts of at most 500 issues, at the end of every run from `services/siweb-connector/src/job.py` through `src/outbox/publisher.py`, with subscription `inventory-in`; extend `infra/tests/test_event_routing.py`
- [X] T041 [US1] Consume it in `services/inventory-service/src/projections/consumer.py` and `apply.py` into `sync_status` and `sync_issues`, with the resolution rules of `data-model.md`
- [X] T042 [US1] Add `GET /sync-issues` to `services/inventory-service/src/api/routes.py`
- [X] T043 [US1] Add `GET /data-quality/sync-issues` to `services/api-bff/src/routes/api.py` and its client `src/clients/inventory.py`
- [X] T044 [US1] Add the list "Incidencias de catálogo y stock" to `apps/web/src/features/quality/QualityScreen.tsx`, with `apps/web/src/api/client.ts` and `es-ES.json`, reusing the existing table and state components
- [X] T045 [US1] Run the full tests of siweb-connector, inventory-service, api-bff, `packages/testing` and `apps/web`; update remaining fixtures that used the old shapes, without weakening an assertion

**Checkpoint**: the catalogue and stock of the simulated ERP match the system exactly, and every problem found on the way is in the review list.

---

## Phase 4: User Story 2 - Movement history feeds demand and forecasts (Priority: P1)

**Goal**: the history loads over several nights within the request limit, then grows daily, and forecasts start from it.

**Independent Test**: load a simulated history with an interruption; demand matches the source and eligible products have a forecast (SC-002, SC-003, SC-005, SC-007).

### Tests for User Story 2 (write first, must fail)

- [X] T046 [P] [US2] Extend `services/siweb-connector/tests/integration/test_backfill.py` and `test_quarantine.py`: a sale with a text document identifier is stored unchanged; each of the 15 reasons is accepted; an unknown reason is recorded as `unknown_reason`; resuming after an interruption leaves no gap or duplicate; received equals stored plus known plus in review
- [X] T047 [P] [US2] Extend `services/siweb-connector/tests/unit/test_bucket.py`: never more than 500 requests in any 60-minute window, across two processes and after a restart; a run waits at most 15 minutes and then reports the budget as exhausted
- [X] T048 [P] [US2] Extend `services/siweb-connector/tests/integration/test_failure_modes.py`: kinds run in the FR-019 order; a kind already complete tonight is skipped; one failing kind does not stop the others and the exit code is 1; a rejected token stops everything at once; an error whose text contains a marker value logs a fixed code and never the marker; runs outside 01:00–06:00 Madrid exit without a request, in winter and summer time
- [X] T049 [P] [US2] Extend `services/inventory-service/tests/test_demand.py` and `test_us2_end_to_end.py`: text identifiers reach demand and `/receipts`, whose answer matches its registered schema; an unknown reason stays out of demand and appears in the review list; losses never count
- [X] T050 [P] [US2] Add `infra/tests/test_blob_pipeline_e2e.py`: the journey of `test_pipeline_e2e.py` against Azurite with no shared folder; no poison message, demand and forecasts present, and every stocked product without a forecast states a reason
- [X] T051 [P] [US2] Add `services/siweb-connector/tests/integration/test_freshness.py`: over eight simulated nights with a catalogue inside the capacity formula, the last success of catalogue, stock totals and movements is never over 30 hours old, movements reach the end of the previous day, and each detail is read again within 7 days (SC-006)

### Implementation for User Story 2

- [X] T052 [US2] Make `reference_id` text in `services/siweb-connector/src/mapping/normalise.py` and in `_movement_row` of `services/inventory-service/src/projections/apply.py`; check the `/receipts` reader and `parse_purchase_ref` in `services/procurement-service/src/orders/reconcile.py` with a numeric-text and a non-numeric case in `test_orders.py`
- [X] T053 [US2] Add the 15 documented reasons and the `unknown_reason` check to `services/siweb-connector/src/mapping/quality.py`
- [X] T054 [US2] Replace the refill rule in `services/siweb-connector/src/ratelimit/bucket.py` with the stored sliding allowance in `rate_budget_log` (one row per minute, shared by all runs, old rows deleted at start) and use it with the 15-minute wait in `src/job.py`
- [X] T055 [US2] Update `services/siweb-connector/src/job.py`: skip kinds already complete tonight, continue after a kind fails, exit codes of `contracts/api-and-job.md`; replace the exception text in `SYNC_FAILED reason=` with the fixed codes of `data-model.md`
- [X] T056 [US2] Set `connectorCron` to `0 23,0-4 * * *` in `infra/bicep/main.bicep` and check the cost and alert tests in `infra/tests/`; the quota alert must not fire on every planned pause (`infra/bicep/modules/alerts.bicep`); set `MMI_SIWEB_REQUESTS_PER_HOUR` to 450 when `deployCostWriter` is true, 500 otherwise
- [X] T057 [US2] Measure open point O5: apply a synthetic 100,000-movement payload with the inventory worker and record time and peak memory in `research.md`. If it exceeds 10 minutes or 1 GiB, split the announced batches in `services/siweb-connector/src/sync/runner.py` and test it

**Checkpoint**: with US1 and US2 the simulated ERP produces forecasts through blob storage. **Do not connect the real ERP yet: US4 comes first.**

---

## Phase 5: User Story 3 - Suppliers and purchase costs arrive linked to products (Priority: P2)

**Goal**: each product lists its suppliers with reference and preferred mark, and tax rates come from the ERP.

**Independent Test**: collect suppliers from the simulated ERP and compare each product's list with the source (SC-009).

### Tests for User Story 3 (write first, must fail)

- [X] T058 [P] [US3] Extend `services/procurement-service/tests/test_consumer.py`: reference and preferred mark stored; a missing cost is never zero; fractions of a cent kept exactly; absent lead time or minimum keeps the buyer's value; a movement's unit cost never creates a supplier cost; a supplier missing from a product in `products_read` is marked removed with one `link_removed` item and keeps its costs, a product not in `products_read` changes nothing, and a returning supplier clears the mark
- [X] T059 [P] [US3] Add `services/procurement-service/tests/test_erp_vat.py`: an ERP rate fills an empty one; a buyer rate is never replaced and a difference opens one `vat_differs` item; differing variants open one `vat_conflict` and give no product rate; clearing the buyer's rate returns to the ERP's; a cost stored without a rate gets a new version when the rate arrives
- [X] T060 [P] [US3] Extend `services/inventory-service/tests/test_projections.py`: the product's VAT rate is set from `variant_details` only when all its variants agree; disagreeing variants, or none sent, leave the stored rate unchanged

### Implementation for User Story 3

- [X] T061 [US3] Write migration `services/procurement-service/migrations/versions/0015_erp_supplier_details.py` and the matching `src/db/tables.py` from `data-model.md`, with a test in `tests/test_migration_0015.py`
- [X] T062 [US3] Emit `variant_details` with both tax rates from kind `lots` in `services/siweb-connector/src/sync/per_item.py`, and `supplier_reference`, `is_preferred` and `products_read` from kind `supplier_costs`
- [X] T063 [US3] Consume `variant_details` in `services/procurement-service/src/consumer.py` and apply the rate rules in `src/costs/directory.py` (`vat_for_product`, `set_vat`), so that `src/suppliers/links.py` and `src/api/costs.py` need no rule of their own
- [X] T064 [US3] Store reference and preferred mark, keep buyer values against absent ERP values, and mark or clear removed links, in `services/procurement-service/src/costs/siweb_import.py`; treat a removed link as no link in `src/costs/writes.py`, `src/suppliers/links.py` and `src/api/costs.py`
- [X] T065 [US3] Set the product VAT rate from `variant_details` in `services/inventory-service/src/projections/apply.py`, and change the `vat_rate` comment in `src/db/tables.py` to "ERP rate only; the buyer's rate lives in procurement"
- [X] T066 [US3] Return `supplier_reference`, `is_preferred` and `link_removed_at` from `GET /costs`, checked against its registered schema, in `services/procurement-service/src/api/costs.py`; show them, and the three new review kinds, in `apps/web/src/features/costs/CostsScreen.tsx`, `apps/web/src/features/suppliers/SupplierReview.tsx`, `apps/web/src/api/client.ts` and `es-ES.json`; extend `CostsScreen.test.tsx` and `SupplierManagement.test.tsx`

**Checkpoint**: suppliers, costs and tax rates need no typing when the ERP has them.

---

## Phase 6: User Story 4 - Safe first connection to the real ERP (Priority: P2)

**Goal**: the owner checks the ERP's answers before collecting, and a later change stops only the affected kind.

**Independent Test**: check a simulated ERP with one field removed and one changed; both are named and no value is shown (SC-008).

### Tests for User Story 4 (write first, must fail)

- [X] T067 [P] [US4] Add `services/siweb-connector/tests/unit/test_shapes.py`: a field absent or of the wrong type in every row of a block of 20 or more is drift; in some rows, or in a last block under 20, it is a bad record; short pages are joined into one block; a complete list without a usable row is drift at any size; an unknown extra field is ignored; a required nullable field may be null
- [X] T068 [P] [US4] Add `services/siweb-connector/tests/integration/test_contract_check.py`: match, differs and not verifiable per kind; exit codes 0, 1, 3 and 4; the search goes on until an example is found and never passes 44 requests; without enough allowance it sends nothing and keeps earlier results; with a simulated clock and slow answers it ends in under 5 minutes; every field difference introduced in turn is found (SC-008); `--accept` works only on `not_verifiable`; the log, report and `contract_checks` contain no value of the simulated data; `json.dumps` of the findings holds only field names, types and counts
- [X] T069 [P] [US4] Extend `services/siweb-connector/tests/integration/test_failure_modes.py`: without a passing or accepted check for the current shapes version, a host that is not the mock gets no collection request; after drift the kind fails with `contract_drift`, nothing of it is announced, and other kinds complete; one defective new movement ends `partial` with `few_rows`, does not move the position, and is stored or reviewed the next night

### Implementation for User Story 4

- [X] T070 [US4] Write migration `services/siweb-connector/migrations/versions/0002_contract_checks.py` and the matching `src/db/tables.py` from `data-model.md`
- [X] T071 [US4] Add the drift and bad-record evaluation to `services/siweb-connector/src/contract/shapes.py` and call it on every block (research R9) in `src/sync/snapshot.py`, `runner.py` and `per_item.py`, before storing any row of the block; keep the movement position when the run ends with `few_rows`
- [X] T072 [US4] Implement `python -m job check` and its `--accept <kind>` option in `services/siweb-connector/src/contract/check.py` and `src/job.py` per `contracts/api-and-job.md`, allowed at any hour
- [X] T073 [US4] Block a kind without a passing or accepted check in `services/siweb-connector/src/job.py`; exempt only the local mock, recognised the way `src/mixing_guard.py` does it; log `SYNC_BLOCKED` and `SYNC_FAILED reason=check_required`
- [X] T074 [US4] Write the runbook `docs/runbooks/first-erp-connection.md` (Spanish): token, check, what to do when a kind cannot be verified, capacity totals, first load, and resetting the movement checkpoint if the deployed job ran before this feature; add the new reasons to `docs/runbooks/failed-sync.md`; in `docs/runbooks/poison-queue.md`, give the new age limits and recovery by collecting again, including moving the movement position back, instead of reinserting an expired data event

**Checkpoint**: the system is safe to connect once the owner approves.

---

## Phase 7: User Story 5 - The owner can see what data the system has (Priority: P3)

**Goal**: the status screen shows, for each kind, last success, completeness, progress and failures in Spanish.

**Independent Test**: interrupt a simulated load halfway and read the status screen.

### Tests for User Story 5 (write first, must fail)

- [X] T075 [P] [US5] Extend `services/inventory-service/tests/test_status_sources.py`: `sync` lists the six kinds, also `blocked` ones and the reasons added by US4; a failure keeps `last_success_at`; `first_load_done` never returns to false
- [X] T076 [P] [US5] Extend `services/api-bff/tests/test_admin_status.py` for the new section
- [X] T077 [P] [US5] Add unit tests in `apps/web/tests/unit/AdminStatusSync.test.tsx`: progress, failure text and loading error

### Implementation for User Story 5

- [X] T078 [US5] Add `sync` to `GET /status/sources` in `services/inventory-service/src/api/status.py`, from the `sync_status` rows that US1 already stores
- [X] T079 [US5] Add the table "Recogida de datos de Siweb" to `apps/web/src/features/admin/AdminStatusScreen.tsx`, with `apps/web/src/api/client.ts` and `es-ES.json`, reusing the existing table and state components

**Checkpoint**: all stories work together.

---

## Phase 8: Polish & release

- [X] T080 [P] Extend `infra/tests/test_migrations_postgres.py` for the migrations in the release (three with US3): upgrade, downgrade, role grants, and `reference_id` conversion with existing rows
- [X] T081 [P] Extend `infra/tests/test_local_load_e2e.py`: the local loader still works with the converted mock, and the refusal to mix local and ERP data is unchanged
- [X] T082 [P] Search `services/*/src` and `infra` for remaining file-only payload access and for the old field names; remove what is left
- [X] T083 Run quickstart steps 1 to 5 and record the outcome of each, including anything not run, in `specs/022-siweb-api-data-extraction/quickstart.md`
- [X] T084 Run `python -m gates run --report gate-report.json` from `scripts/`, ruff, Prettier and markdownlint on changed files; fix failures

### Owner steps (need approval or access; not for an agent)

- [ ] T085 Deploy inventory-service before the connector, with the approved workflow in `.github/workflows/deploy.yml`; keep the connector schedule from collecting until T086 passes
- [ ] T086 Complete Gate 0 (feature 001, T129) and run `python -m job check` per `docs/runbooks/first-erp-connection.md`; record results in the internal wiki, not in this repository
- [ ] T087 Follow the first load on Estado and confirm open points O1 to O6 and SC-003 (7 nights) and SC-006, per step 6 of `specs/022-siweb-api-data-extraction/quickstart.md`

---

## Dependencies & Execution Order

```text
Phase 1 ─> Phase 2 ─> US1 ─> US2 ─┬─> US4 ─┬─> Phase 8 ─> owner steps
                                  ├─> US5 ─┤
                                  └─> US3 ─┘ (US3 may also come after the owner steps)
```

- **US1 before US2**: both edit the connector mapping and `apply.py`, and US2 uses the column type from T032. US1 also carries the status event and the issue list, because connector problems reach the review list only through them.
- **US3, US4 and US5** do not need each other's results. They share files, so do not edit these at the same time: `per_item.py` (T062, T071), `es-ES.json` and `client.ts` (T066, T079).
- **US4 and US5 are required before the first real load**, although they are P2 and P3: US4 makes it safe and T087 follows it on Estado. T085 to T087 need every other task except those of US3 (T058 to T066).
- **US3 is the only story that can come later.** If it does, repeat T080 to T084 for its changes; rates and references then arrive with the next detail cycle (up to 7 days).
- Within a story: tests, then migration, connector, consumer, API, screen.

## Parallel Examples

- **Phase 2**: T007–T010 together; after T012, T013–T016 together (one service each) beside T019 to T022, which go in order.
- **US1**: T023–T031 together. **US2**: T046–T051 together.
- **US3**: T058–T060 together. **US4**: T067–T069 together. **US5**: T075–T077 together.

## Implementation Strategy

1. **MVP**: Phases 1 to 3. Correct catalogue and stock, with their review list, verifiable on the simulated ERP.
2. **Forecasts**: add US2. This meets the purpose of the request with simulated data.
3. **Real data**: add US4, US5 and Phase 8, then the owner steps. US3 can follow, but until then the buyer still types tax rates.

Suggested pull requests: Phases 1 and 2, US1, US2, US4, US5 with Phase 8, US3. Phases are numbered by spec priority; this is the order of delivery.

## Requirement Coverage

| Requirement | Tasks |
| --- | --- |
| FR-001 to FR-005 | T023–T045 |
| FR-006 to FR-009 | T046, T049–T053, T057 |
| FR-010 to FR-014 | T058–T066 |
| FR-015, FR-017 | Rules above; existing `test_allowlist.py` stays unchanged |
| FR-016 | T024, T033, T048, T055 |
| FR-018, FR-019 | T002, T023, T034, T047, T048, T054–T056 |
| FR-020 to FR-022 | T067–T074 |
| FR-023 | T028, T029, T035, T040–T044, T046, T078 |
| FR-024 | T010, T020–T022 |
| FR-025 | T075–T079 |
| FR-026 | T007–T009, T011–T018, T050, T074 |
| SC-006, SC-008 | T051, T068, T087 |

## Phase 9: Convergence

Complete this phase before T085 to T087. Each task starts with a failing test.

- [X] T088 CRITICAL: Treat an ERP answer whose `data` is absent or not a list as invalid, never as an empty list, in `services/siweb-connector/src/client/reader.py`, `src/sync/per_item.py`, `src/sync/runner.py` and `src/contract/check.py`: the kind stops or the item is not counted as read, and the check reports `differs`; leave a product with a malformed supplier row out of `products_read`, so no supplier link is marked as removed by a failed or defective answer, per Constitution "Additional Constraints", FR-010, FR-022 (contradicts)
- [X] T089 CRITICAL: Keep a negative stock level as reported and open `negative_stock` for it in `_lots` and `_warehouse_snapshots` of `services/inventory-service/src/projections/apply.py`, also when the variant's total is positive; today the level is dropped without an issue, per Constitution "Additional Constraints", spec edge case "Stock is negative" (contradicts)
- [X] T090 Judge the entries of `stock_levels` as rows of their own in `judge` (`services/siweb-connector/src/contract/shapes.py`) and `findings` (`src/contract/check.py`), so that a renamed or retyped level field is drift, and `differs` in the check, when other variants in the block have no levels, per FR-022, SC-008 (partial)
- [X] T091 Send a list row without a usable `id` to review and continue with the rest when kinds `lots` and `supplier_costs` list their items in `services/siweb-connector/src/sync/per_item.py`; today one such row ends the kind with `KeyError`, per FR-022 (partial)
- [X] T092 Save and announce the items already read when an ERP or network error, or a rejected token, ends a run in `services/siweb-connector/src/sync/per_item.py`, so the next run does not request them again in the same cycle; in `src/sync/runner.py`, close the `sync_runs` row that such an error leaves as `running`, per FR-018 (contradicts)
- [X] T093 Exclude services from the stockout and expiry risks of `evaluate_risks` in `services/inventory-service/src/risk/daily.py`, with a case in `tests/test_service_items.py`, per FR-004, SC-004 (partial)
- [X] T094 List supplier links that have no cost, with the cost shown as missing, in `GET /costs` and the supplier's link list (`services/procurement-service/src/api/costs.py`, `src/suppliers/links.py`) and their screens, and keep the lead time and minimum quantity of such a link in `src/costs/siweb_import.py`; change the contract and its schema first if the response changes, per US3/AC2, FR-010 (partial)
- [X] T095 End the check as `CHECK_INCOMPLETE`, storing the kinds already read, on an `httpx` timeout or connection error or an answer that is not JSON in `services/siweb-connector/src/contract/check.py`, per FR-020, US4/AC1 (partial)
- [X] T096 Correct the movement counts in `services/siweb-connector/src/sync/runner.py`: after drift nothing is reported as stored, and a row without a usable `id` counts as received and in review, so that received equals stored plus known plus in review, per FR-023, SC-002 (partial)
- [X] T097 Set a product's VAT rate in `_vat_from_details` of `services/inventory-service/src/projections/apply.py` only when all its variants agree, including variants received in earlier batches, per FR-012, T065 (partial)
- [X] T098 Keep the last ERP rate in `erp_vat_rate` when the ERP sends none, in `apply_erp_vat` of `services/procurement-service/src/costs/directory.py`, per plan: data-model `product_refs.erp_vat_rate` (partial)
- [X] T099 Align `GET /sync-issues` in `services/inventory-service/src/api/routes.py` with `contracts/api-and-job.md`: the `open` query is not implemented and the returned `kind` is not documented, per plan: contract `GET /sync-issues` (partial)

## Phase 10: Convergence

Complete this phase before T085 to T087. Each task starts with a failing test.

- [X] T100 CRITICAL: Send a record with a fractional quantity or stock figure to review instead of truncating it: `quantity` of movements (`services/siweb-connector/src/mapping/quality.py`, `normalise.py`), the totals and reorder point of variants (`src/contract/shapes.py`, `src/sync/snapshot.py`), and the lead time and minimum quantity of supplier links; today `int()` turns -1.5 into -1 with no issue, per Constitution "Additional Constraints", `contracts/erp-read-shapes.md` rules (contradicts)
- [X] T101 Retry a data event whose payload cannot be read because of a temporary failure for at least 6 days, in `packages/contracts/python/mmi_common/dispatch.py` and `bus.py` (both buses); today the fifth failed delivery moves it to poison, about 50 minutes with the 10-minute worker schedule. Keep the delivery limit for failing handlers and commands, and update `docs/runbooks/poison-queue.md`, per FR-026 (contradicts)
- [X] T102 Do not count a product as missing when the ERP listed it but its row was defective: announce the identifiers in review from `services/siweb-connector/src/sync/snapshot.py` (contract and schema first) and use them in `_products` of `services/inventory-service/src/projections/apply.py`; without a usable identifier, count no product as missing that night. Today three such nights mark it discontinued, per FR-001, FR-022 (contradicts)
- [X] T103 Show movements rejected for their shape in the review list, by fixed code and without values: `services/siweb-connector/src/sync/runner.py` leaves them out of the payload and of the status event's issues, whose schema has no `movement` entity, so only a count reaches the screen. Change the schema, `data-model.md` and the texts of `apps/web/src/i18n/es-ES.json` as needed, per FR-022, FR-023 (partial)
- [X] T104 Keep a variant in the stock history, classification and forecast from its own latest snapshot when it has none on the newest date, in `rebuild` of `services/inventory-service/src/demand/rebuild.py`; today one night without `total_on_hand` removes it from the forecast input with no reason, per FR-005, SC-005 (contradicts)
- [X] T105 Ignore a `siweb.sync.completed` event older than the last one applied to the same item, in `services/inventory-service/src/projections/` and `services/procurement-service/src/costs/`, for lots, catalogue rows, tax rates and supplier links; movements are always applied. A late event now replaces newer data, and T101 makes late events more likely, per plan: research R7 "Message age" (partial)
- [X] T106 Report the progress of the whole cycle, not of its last run, once a kind that took several runs is complete, in `kind_states` of `services/siweb-connector/src/outbox/publisher.py`; today a finished kind can show "995 de 1.000", per FR-025, US5/AC1 (partial)
- [X] T107 Open no `stock_mismatch` for a variant with unlimited stock, and close an open one when it becomes unlimited, in `_compare_with_total` and `_variants` of `services/inventory-service/src/projections/apply.py`; today its levels are compared with the last total from before the change, per FR-003 (partial)
- [X] T108 Load further pages of "Incidencias de catálogo y stock" with `offset` in `apps/web/src/features/quality/SyncIssues.tsx`; today the fifth page asks for 250 rows, above the limit of 200, so the request fails and later issues cannot be seen, per FR-022, plan: contract `GET /sync-issues` (partial)

## Phase 11: Convergence

Complete this phase before T085 to T087. Each task starts with a failing test.

- [X] T109 Share the nightly allowance so that supplier data stays under 7 days old whenever the capacity formula of research R8 holds: in `services/siweb-connector/src/job.py` and `src/sync/per_item.py`, do not start a new `lots` cycle while a `supplier_costs` cycle is unfinished or due. Today `lots` starts again every night and runs first; in a simulation of 200 variants and 100 products with 41 requests per hour, using about a quarter of the weekly capacity, supplier lists went 14 days without being read. Extend `tests/integration/test_freshness.py` to supplier lists and to a catalogue close to one night's capacity, per SC-006, plan: research R8 "Capacity" (contradicts)
- [X] T110 Send a record whose text is longer than its column to review, by fixed code, and apply the rest: names, SKU, batch, `reference_id`, `reference_number` and movement type in `services/siweb-connector/src/contract/shapes.py`, with the same limits as `services/inventory-service/src/db/tables.py` and `services/procurement-service/src/db/tables.py` (supplier name, `supplier_reference`, currency). Today PostgreSQL refuses the whole payload and it ends in poison after 5 deliveries; movements already announced are not sent again. SQLite hides this, so test on PostgreSQL, per FR-022, FR-007 (contradicts)
- [X] T111 Save the movement position when the newest movement has a timestamp that cannot be read: `_newest` and `_save_checkpoint` of `services/siweb-connector/src/sync/runner.py` parse it again and raise `ValueError`, so the whole run is rolled back and no movement is stored until a newer one arrives. Take the date from the newest movement with a readable one, per FR-022 (contradicts)
- [X] T112 Judge each block as soon as it is complete and stop reading at the first drift, in `services/siweb-connector/src/sync/per_item.py`, `runner.py` and `snapshot.py`. Today the judgement comes after the last request: 1,000 changed variant details cost 1,005 requests, repeated every hour, which leaves none for supplier data, per FR-022, spec edge case "The ERP changes a field later" (contradicts)
- [X] T113 Leave out of stock risks, stock export and proposals the variants that are not active: those the ERP marks inactive (`is_active` is documented for `/variants`, but `contract/shapes.py` drops it), those missing from several complete lists, as products already are, and those of a discontinued product. Today `evaluate_risks` in `services/inventory-service/src/risk/daily.py` reports all three as stockouts and `GET /export/stock` keeps their last stock. Contract and schema first; change `data-model.md` and `contracts/erp-read-shapes.md`, per FR-001 (partial)
- [X] T114 Open no `missing_stock` or `unusable_stock_detail` issue for a service that arrives without stock figures, and close open ones when a product becomes a service, in `services/inventory-service/src/projections/apply.py` and for the issues sent by `services/siweb-connector/src/sync/per_item.py`; today each service without a total is listed for review, per FR-004 (partial)
- [X] T115 Leave variants with unlimited stock out of the expiry risk (`services/inventory-service/src/risk/daily.py`) and write no warehouse snapshot for them (`_warehouse_snapshots` in `src/projections/apply.py`), per FR-003, plan: data-model `variants.is_infinite_stock` (contradicts)
- [X] T116 Correct the counts of `lots` and `supplier_costs` in `kind_states` of `services/siweb-connector/src/outbox/publisher.py`, so that received equals stored plus known plus in review in one unit: today items read are compared with rows stored, and 500 products without suppliers are reported as 500 "known". Also store the failed run in `sync_runs` when an ERP error ends a list in `src/sync/snapshot.py`; today there is no row and the counts shown are those of an earlier run, per FR-023, SC-002 (partial)
- [X] T117 Keep the purchase tax rate of each variant, or record in `research.md` R6 why it is not needed: the connector sends `cost_tax_rate` in `variant_details` and neither inventory-service nor procurement-service reads it, per FR-012 (partial)

## Phase 12: Convergence

Complete this phase before T085 to T087. Each task starts with a failing test.

- [X] T118 Show in Spanish why a product has no forecast, always, in `apps/web/src/features/dashboard/ProductDetail.tsx`: today the reasons appear as English codes (`too_sparse, new`), and a stocked product without any movement, which has no segment, only shows "Todavía no hay previsión", per US2/AC5, SC-005, plan: Spanish user interface (partial)

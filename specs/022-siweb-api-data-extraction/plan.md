# Implementation Plan: Real ERP data for forecasts (Siweb360 documented interface)

**Branch**: `022-siweb-api-data-extraction` | **Date**: 2026-12-20 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/022-siweb-api-data-extraction/spec.md`

## Summary

Correct the existing collection; do not build a second one. Four problems stop real data from producing forecasts:

1. **Wrong fields.** Lots, unlimited stock, services, tax rates, units and document identifiers follow the simulated ERP, not the documented one. The mappers and the mock move to the documented fields ([R1–R6](research.md), [R12](research.md)).
2. **Data does not cross services in Azure.** Workers read and write local files only, so every payload would be rejected. One shared blob module replaces the file classes ([R7](research.md)).
3. **Too few requests per night, and a limit that can be exceeded.** Hourly runs inside the night window share a stored 60-minute allowance ([R8](research.md)).
4. **No protection or visibility.** A check before the first connection, mismatch detection on every collection, and status on the existing screens ([R9–R11](research.md)).

## Technical Context

**Language/Version**: Python 3.12 (services), TypeScript 5 / React 18 (apps/web)

**Primary Dependencies**: FastAPI, SQLAlchemy, Alembic, httpx, `azure-storage-blob` (already used by three services; procurement-service gains it)

**Storage**: PostgreSQL, one schema per service (3 migrations); Azure Blob Storage (one new private container); Storage Queues

**Testing**: pytest per service, Azurite for blob tests, PostgreSQL migration tests, Vitest, `python -m gates run`

**Target Platform**: Azure Container Apps jobs and apps (scale to zero); local Docker Compose

**Project Type**: web application with domain services and a scheduled connector

**Performance Goals**: up to 2,500 ERP requests per night; a 100,000-movement payload applied within the worker's 10 minutes

**Constraints**: at most 500 ERP requests in any 60 minutes; read-only; 1 GiB workers; EUR 120/month shared budget; es-ES only; synthetic data in the repository

**Scale/Scope**: 6 kinds of data, 4 services, gateway pass-through, 5 screens, 1 new event

## Constitution Check

*GATE: passed before Phase 0 research; re-checked after Phase 1 design.*

| Principle | Check | Result |
| --- | --- | --- |
| I. Least-privilege integrations | GET only, no path added to the allowlist, no write; the token stays with the connector identity; the check command uses the same client | Pass |
| II. Privacy and synthetic data | Stored payloads keep only the listed fields; check results hold names and types; the owner's interface file is not committed; fixtures are synthetic | Pass |
| III. Explainable, human-controlled purchasing | No change to approval or proposal rules; costs stay decimal and versioned; a buyer's tax rate is never replaced | Pass |
| IV. Contract-first boundaries | One new event, one new endpoint and every changed response (`/export/stock`, `/receipts`, SKU detail, `/costs`, `/status/sources`) registered through Agent 00 first, each with a contract test; no cross-schema access | Pass, requires Agent 00 registration and `gates run` |
| V. Tested, observable, cost-bounded | Tests for each difference, drift, limits and blob transport; failures logged as fixed codes, never exception text; existing alerts reused; one container and at most about 100 job minutes per night | Pass once ADR-026 records the container and `guardrails.json` allows it |
| Gate 0 | Unverified ERP behaviour is listed as open points and blocked by the check (FR-021); T129 still precedes live collection | Pass |

No violations, so Complexity Tracking is left out.

**Post-design re-check**: the design adds one shared module, one event, three small tables and one container. `event-payloads` has three writers (four if the cost writer is deployed) where the raw container has one; the checksum carried in the queue message covers tampering. All gates still pass.

## Project Structure

### Documentation (this feature)

```text
specs/022-siweb-api-data-extraction/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── erp-read-shapes.md
│   ├── events.md
│   └── api-and-job.md
├── checklists/requirements.md
└── tasks.md            # /speckit-tasks
```

### Source code touched

```text
packages/contracts/
├── events/siweb.sync.status.v1.schema.json   # new; generated types follow
└── python/mmi_common/
    ├── blobs.py                # new: reader and writer from the environment
    └── dispatch.py             # temporary read failures retry instead of poison
packages/testing/src/
├── siweb_mock/app.py           # answers in the documented shapes
├── generator/dataset.py        # product type, unlimited stock, text identifiers
└── export_loader/to_mock.py    # same internal dataset fields
services/siweb-connector/
├── src/contract/shapes.py      # new: expected fields, drift and bad-record rules
├── src/contract/check.py       # new: `job check`
├── src/job.py                  # order, skip, continue after failure, status event
├── src/ratelimit/bucket.py     # stored 60-minute allowance
├── src/sync/{per_item,snapshot,runner}.py
├── src/mapping/{normalise,quality}.py
└── migrations/versions/0002_contract_checks.py
services/inventory-service/
├── src/projections/{apply,consumer}.py, src/worker.py, src/main.py
├── src/demand/publisher.py     # payload names with a content hash
├── src/api/{routes,status}.py, src/risk/daily.py, src/dashboard/{kpis,sku}.py
└── migrations/versions/0012_erp_documented_fields.py
services/procurement-service/
├── src/consumer.py, src/worker.py, src/main.py
├── src/costs/{siweb_import,directory}.py
└── migrations/versions/0018_erp_supplier_details.py
services/forecast-service/src/{worker,job,main}.py   # shared blob module only
services/siweb-cost-writer/src/{job,writer/consumer}.py   # shared blob module only; stays switched off
services/api-bff/src/routes/api.py                   # sync-issues pass-through
apps/web/src/features/{admin,quality,costs,suppliers,dashboard}/   # five screen changes, es-ES texts
infra/bicep/                    # container with expiry rule, roles, environment, connector schedule
infra/bicep/guardrails.json     # allow the extra private container (ADR and cost review)
infra/tests/                    # blob end-to-end, wiring and storage policy
docs/adr/                       # 005 amended (schedule, allowance); 026 new (event payload storage)
docs/runbooks/                  # first connection, checkpoint reset
```

**Structure Decision**: keep the existing services and their boundaries. New code goes where its owner already is; only blob access moves to `mmi_common`, because four copies of the file-only version caused R7. The duplicated reader and writer classes are deleted. The connector keeps its own store, which also handles retention.

## Delivery order

Each step can be released on its own.

| Step | Content | Stories |
| --- | --- | --- |
| 1 | Shared blob module, container, worker wiring, Azurite end-to-end test | FR-026, needed by all |
| 2 | Documented mock and shapes table; catalogue, stock and movement fixes; status event and issue list | US1, US2 |
| 3 | Allowance, hourly schedule, skip and continue rules | US2 (first load) |
| 4 | Check command and drift blocking. **Required before any real connection** | US4 |
| 5 | Status table. **Required before the first real load**, which is followed on it | US5 |
| 6 | Supplier details and tax rates. The only step that can come after the first load | US3 |

## Risks

- **The real ERP differs from its documentation.** The check stops the load before any data is stored.
- **`reference_id` migration rewrites the movements table.** Quick while the table is empty or small; run it before the first load.
- **The first load takes several nights.** Its length depends on the catalogue size, which the check reports.
- **Stopped workers.** After step 1, messages rejected earlier stay in the poison queues. The connector's full lists repeat nightly, but already announced movements would not be sent again. If the deployed job has run before, reset the movement checkpoint before the first load; the runbook covers it.

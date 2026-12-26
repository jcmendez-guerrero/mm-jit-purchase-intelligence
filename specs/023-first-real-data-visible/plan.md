# Implementation Plan: First real data visible in the deployed system

**Branch**: `023-first-real-data-visible` | **Date**: 2026-12-25 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/023-first-real-data-visible/spec.md`

## Summary

The deployed processes cannot obtain any token because nothing tells them which identity to use, and the services have no registered destination to ask for access to each other. The plan repairs both in infrastructure, adds a verification that makes a broken deployment fail, corrects the alerts that were never created, and shows the state of the data in one banner. It adds one contract, one read route per layer, two operator scripts and no stored secret or table.

## Technical Context

**Language/Version**: Python 3.12 (services), TypeScript with React (web), Bicep, Bash

**Primary Dependencies**: FastAPI, SQLAlchemy, Alembic, azure-identity, PyJWT; all already in use

**Storage**: PostgreSQL, one schema per service; no new table

**Testing**: pytest, Vitest, Playwright, the text checks of `infra/tests`, `python -m gates run`

**Target Platform**: Azure Container Apps (apps and jobs)

**Project Type**: monorepo of web services plus a web application

**Performance Goals**: the state read adds one small request per screen session; the preflight ends in under 1 minute per service

**Constraints**: public repository without real names or identifiers; EUR 120 per month shared; at most 500 ERP requests per hour; read-only towards the ERP

**Scale/Scope**: 5 services, 2 Bicep modules, 6 alert rules to create (5 missing, 1 new), 1 banner

No open clarification remains. Two points can only be confirmed at deployment: the mute duration of the alerts (R4) and the directory policy on identifiers (R2).

## Constitution Check

*GATE: checked before Phase 0 and again after Phase 1.*

| Principle | Before | After design |
| --- | --- | --- |
| I. Least-privilege integrations | Pass | Pass: no ERP operation added; `check` and `sync` use the existing allowlist, allowance and first-connection block. Each identity keeps its own grants |
| II. Privacy and synthetic data | Pass | Pass: preflight and alerts carry fixed codes only; tests are synthetic |
| III. Explainable, human-controlled purchasing | Pass | Pass: partial data is announced; no purchase rule changes |
| IV. Contract-first boundaries | Pass | Pass: `data_status.v1` is written first and registered; service access becomes audience-scoped, as this principle requires |
| V. Testable, observable, cost-bounded | Pass, and this feature restores the missing signals | Pass: no always-on resource. Six more alert rules cost about EUR 4.60 a month, 4 % of the shared budget (research R4) |
| Additional constraints: public content | Pass | Pass: client ids travel as GitHub secrets |

No violation needs justification.

## Project Structure

### Documentation (this feature)

```text
specs/023-first-real-data-visible/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── data-status.md
│   └── platform-settings.md
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
infra/bicep/modules/containerApp.bicep, containerAppJob.bicep   # AZURE_CLIENT_ID
infra/bicep/modules/serviceJobs.bicep                           # preflight after migrations
infra/bicep/modules/alerts.bicep                                # corrected and new rules
infra/bicep/main.bicep, main.bicepparam.example                 # API client ids
.github/workflows/deploy.yml                                    # pass the client ids
infra/tests/                                                    # wiring and alert tests
packages/contracts/dto/data_status.v1.schema.json               # plus baseline and generated types
packages/contracts/python/mmi_common/service.py, preflight.py   # Entra audience; new module
services/inventory-service/src/api/status.py, dashboard.py      # state read; indicator fallback
services/siweb-connector/migrations/versions/                   # clear the saved position once
services/api-bff/src/routes/                                    # GET /api/data-status
apps/web/src/app/                                               # banner in the shell, route flag
scripts/setup-service-identities.sh, start-connector-job.sh
docs/runbooks/, docs/adr/, docs/architecture/integration/
```

**Structure Decision**: the existing monorepo layout. Shared behaviour goes in `mmi_common` and the two Bicep modules, so no service repeats it.

## Delivery order

1. Identity, service access and preflight, in one pull request: without them nothing else can be verified in the deployed environment.
2. Alerts, before the first deployment, because it switches them on; and the data state, which may follow. Both can be developed in parallel with 1.
3. Owner steps of `quickstart.md`, section B. They need the owner's approval and are not automated.

## Complexity Tracking

No constitution violation to justify.

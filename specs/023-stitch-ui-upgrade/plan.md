# Implementation Plan: Stitch Look, Tabbed Settings and Large-Data Tables and Charts

**Branch**: `claude/zealous-grothendieck-f53329` (feature `023-stitch-ui-upgrade`) | **Date**: 2026-12-25 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/023-stitch-ui-upgrade/spec.md`

## Summary

The web app adopts the Stitch look through its existing tokens and shared components, gains a collapsible navigation panel, addressable tabs in Configuración and Administración, one shared table that works over the complete list, and time charts with period selection. The services that own the data gain paged reads; nothing they calculate changes.

The approach adds no runtime dependency, no service and no database migration. Tables and charts extend `DataTable` and Recharts. Search, filter, sort and page run in the owning service through one shared helper ([research.md](research.md) R5, R6). Charts receive daily points and group them in the browser without hiding peaks (R9).

Delivery order: look and navigation (US1, US2), tabs (US3), tables (US4), charts (US5), product search (US6). Each stage can be released alone.

## Technical Context

**Language/Version**: TypeScript 5 with React 18 (`apps/web`), Python 3.12 (`api-bff`, `inventory-service`, `procurement-service`, `forecast-service`)

**Primary Dependencies**: react-router-dom 7, i18next, Recharts 2, FastAPI, SQLAlchemy Core, the shared `mmi_common` package; no new runtime dependency

**Storage**: PostgreSQL, existing schemas, read only for this feature; no migration planned. Display preferences stay in the browser's local storage

**Testing**: pytest (unit, API, contract, scale), Vitest, Playwright with axe; synthetic fixtures from `packages/testing` only

**Target Platform**: Azure Container Apps (scale to zero) and local compose; current desktop browsers, usable down to 375 px

**Project Type**: web application (SPA, gateway, domain services)

**Performance Goals**: first rows within 2 s and search, filter, sort or page within 1 s in 95% of attempts with 10,000 products, 50,000 audit entries and 3 years of daily history (SC-004); charts readable within 2 s and period selection within 1 s (SC-005); navigation toggle within 0.3 s (SC-010)

**Constraints**: JavaScript total at most 350 kB gzip and charts chunk at most 160 kB (existing limits, not raised); no third-party assets; EUR 0 added fixed cost; no new or changed Siweb request; the gateway does no money arithmetic (ADR-023); costs, notes, ERP ids and customer data stay where they are allowed today

**Scale/Scope**: 11 destinations, 9 tabs, 17 server-paged lists ([contracts/list-register.md](contracts/list-register.md)), 6 user stories, 49 functional requirements

## Constitution Check

*Gate: passed before research; re-checked after design. Constitution v1.6.0.*

| Principle | Result |
|---|---|
| I Least-privilege integrations | Pass. No Siweb path is added or changed; every new route is a read inside MMI. New routes use the same role check as the read they extend (R7). |
| II Privacy and synthetic data | Pass. Customer search text never enters the page address, history or preferences (R4). Fixtures, tests and screenshots are synthetic; Stitch sample content is not copied (R1). |
| III Explainable, human-controlled | Pass. No calculation, approval rule or second-factor check changes. Charts state their grouping; lists state how many records exist. |
| IV Contract-first | Pass. Schemas and the contract matrix change first. Existing shapes gain optional fields only; lists that are bare arrays get a new endpoint and schema, and the old one stays (R6). |
| V Testable, observable, cost-bounded | Pass. Tests precede implementation in each story; scale tests cover SC-004 and SC-005; no always-on resource. |

Post-design re-check: still pass; no violation to justify.

## Project Structure

### Documentation (this feature)

```text
specs/023-stitch-ui-upgrade/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── ui-patterns.md       # look, navigation, tabs, table and chart behaviour
│   ├── paged-lists-api.md   # query, envelope, endpoints, product search
│   └── list-register.md     # every list: owner, mode, sort keys, filters
├── checklists/requirements.md
└── tasks.md                 # created by /speckit-tasks
```

### Source Code (repository root)

```text
packages/contracts/dto/                                      # page_info.v1 and the paged schemas
packages/contracts/python/mmi_common/paging.py               # new: search, filter, sort, page, version
packages/testing/src/generator/large.py                      # new: large synthetic dataset
docs/architecture/integration/contract-matrix.json           # new schemas and endpoints
services/inventory-service/src/api/{routes,dashboard,quality}.py
services/inventory-service/src/dashboard/{filters,kpis,drilldown}.py   # three-year range, grouping by day in SQL, search
services/inventory-service/src/quality/portfolio.py
services/procurement-service/src/api/{costs,proposals,suppliers,scenarios,policies,special_orders}.py
services/forecast-service/src/{imports_api,api}.py           # quarantine page, policy history total
services/api-bff/src/routes/{api,dashboard,quality,policies,suppliers,scenarios,imports,special_orders,admin_audit,local_load}.py
services/api-bff/src/db/roles.py                             # audit page and count
packages/testing/src/export_loader/app.py                    # local-only review and difference pages
apps/web/public/theme-init.js                                # navigation state before first paint
apps/web/src/styles/{tokens,shell,components}.css
apps/web/src/app/{AppShell,Navigation,CommandPalette,App}.tsx, routes.ts
apps/web/src/ui/                                             # DataTable, Tabs, FigureCard, useTableView, usePreferences
apps/web/src/features/dashboard/charts/                      # TimeSeriesChart, PeriodSelector, AbcXyzMatrix, bucketing
apps/web/src/features/*                                      # screens adopt the shared components
apps/web/src/i18n/es-ES.json
apps/web/tests/{unit,e2e}/, services/*/tests/
```

**Structure Decision**: reuse the existing web app, gateway and services. The only new shared code is `mmi_common/paging.py`, because three services and the gateway need the same search and ordering rules.

## Complexity Tracking

No constitution violations.

---
description: "Task list for feature 023, Stitch look, tabbed settings and large-data tables and charts"
---

# Tasks: Stitch Look, Tabbed Settings and Large-Data Tables and Charts

**Input**: Design documents from `specs/023-stitch-ui-upgrade/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included. `AGENTS.md` requires tests before implementation within a story. All fixtures are synthetic (`packages/testing`); nothing calls a real Siweb host.

**Organization**: Tasks are grouped by user story. Each story can be released alone after Phase 2.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1 look, US2 navigation panel, US3 tabs, US4 large tables, US5 charts, US6 product search

---

## Phase 1: Setup

**Purpose**: a known starting point.

- [X] T001 Run `npm ci`, `npm run build`, `npm run check:bundle`, `npm test` and `npx playwright test` in `apps/web`, and record the bundle sizes and the number of passing tests under R9 in `specs/023-stitch-ui-upgrade/research.md`
- [X] T002 [P] Compare the colours, spacing and radii in `specs/023-stitch-ui-upgrade/contracts/ui-patterns.md` with the five Stitch screens in both appearances and correct any value (values only; no export, screenshot or sample text enters the repository)

---

## Phase 2: Foundational (blocking)

**Purpose**: tokens, preferences and components that every story uses.

### Tests first

- [X] T003 [P] Extend `apps/web/tests/unit/ui/theme-contrast.test.ts` with every text, pill, chart, control-border and focus pair of the new tokens in both appearances
- [X] T004 [P] Extend `apps/web/tests/unit/ui/preferences.test.ts`: `mmi.ui.nav` and `mmi.ui.table.<id>` store and read back, damaged values give the default, and the identifying column is refused in `hidden`
- [X] T005 [P] Write `apps/web/tests/unit/ui/Tabs.test.tsx`: roles and names, arrows, Home and End move focus only, Enter and Space open, hidden tabs are not rendered

### Implementation

- [X] T006 Update the light and dark tokens in `apps/web/src/styles/tokens.css` to contracts/ui-patterns.md section 1, adding tokens for the raised panel, figure card and data marks
- [X] T007 [P] Extend the store in `apps/web/src/ui/usePreferences.ts` with navigation state and per-table preferences (data-model.md, "Display preferences")
- [X] T008 [P] Create `apps/web/src/ui/Tabs.tsx` and its styles in `apps/web/src/styles/components.css` (contracts/ui-patterns.md section 4)
- [X] T009 [P] Create `apps/web/src/ui/FigureCard.tsx`: label, icon, figure, note and an optional progress bar with a text value

**Checkpoint**: shared pieces ready; stories can start.

---

## Phase 3: User Story 1 - The app looks like the Stitch design (Priority: P1)

**Goal**: every screen follows the approved patterns in both appearances, with unchanged behaviour.

**Independent test**: open every screen with synthetic data in light and dark and check contracts/ui-patterns.md sections 1 and 2.

### Tests first

- [X] T010 [P] [US1] Extend `apps/web/tests/e2e/layouts.spec.ts` with the block order of Panel, Propuestas, product page, Calidad and Administración at 1280, 768 and 375 px, and the ABC/XYZ matrix: nine cells with printed values, each opening its products, without amounts for a viewer
- [X] T011 [P] [US1] Write `apps/web/tests/e2e/stitch-exclusions.spec.ts`: on every route, none of the left-out elements of the spec is present, and at most one primary button is visible
- [X] T012 [P] [US1] Extend `apps/web/tests/e2e/a11y-all-routes.spec.ts` to run in light and dark, at 1280, 768 and 375 px and at 200% zoom, and to check that a focused control is never under a fixed bar (FR-032, FR-047)
- [X] T013 [P] [US1] Write `services/inventory-service/tests/test_sku_demand.py`: the daily series of one SKU equals the generated rows, days without data are absent, an unknown SKU gives 404, no ERP id is returned

### Implementation

- [X] T014 [US1] Restyle the shared components in `apps/web/src/styles/components.css` and `apps/web/src/styles/base.css`: panels, buttons, pills, tables, filter panel, drawer, dialog with fixed footer, wide and narrow columns, equal-width digits, scroll padding
- [X] T015 [US1] Restyle header and page band in `apps/web/src/app/AppShell.tsx`, `apps/web/src/ui/PageHeader.tsx` and `apps/web/src/styles/shell.css`: location trail, title, status line, actions, appearance switch and signed-in user
- [X] T016 [US1] Add `packages/contracts/dto/sku_demand.v1.schema.json`, generate the models with `packages/contracts/tools/codegen.py` and register `GET /dashboard/skus/{sku}/demand` and its gateway endpoint in `docs/architecture/integration/contract-matrix.json`
- [X] T017 [US1] Implement `GET /dashboard/skus/{sku}/demand` in `services/inventory-service/src/api/dashboard.py` with `demand_trend` and `forecast_series` over one product, and forward it in `services/api-bff/src/routes/dashboard.py`
- [X] T018 [P] [US1] Create `apps/web/src/features/dashboard/charts/AbcXyzMatrix.tsx` as a table of nine buttons
- [X] T019 [US1] Arrange `apps/web/src/features/dashboard/DashboardScreen.tsx` as the pattern table says, using `FigureCard` for the indicators and the weekly budget, and the ABC/XYZ matrix
- [X] T020 [P] [US1] Arrange `apps/web/src/features/dashboard/SkuDetailPage.tsx`: heading, figure cards, demand and forecast beside the stock diagnosis, lots by expiry date
- [X] T021 [P] [US1] Arrange `apps/web/src/features/proposals/ProposalsScreen.tsx`: supplier tabs with line counts through `Tabs`, condition cards, lines and a footer with the total always visible
- [X] T022 [P] [US1] Arrange `apps/web/src/features/quality/QualityScreen.tsx`, `QualitySummary.tsx` and `PortfolioView.tsx` with figure cards above the lists
- [X] T023 [P] [US1] Adopt header, panels and one primary action in `apps/web/src/features/costs/`, `suppliers/`, `scenarios/` and `orders/`
- [X] T024 [P] [US1] Adopt the same in `apps/web/src/features/imports/`, `localload/`, `policies/` and `admin/`, and in `apps/web/src/app/LoginScreen.tsx`, `NoAccess.tsx` and `NotFound.tsx`
- [X] T025 [US1] Add the new texts to `apps/web/src/i18n/es-ES.json`, and check that the baselines in `apps/web/tests/unit/hardcoded-colors.baseline.json` and `hardcoded-strings.baseline.json` do not grow
- [X] T026 [US1] Run the existing unit and e2e suites in `apps/web/tests`; change a selector only where the layout moved, never an expected business result

**Checkpoint**: the look is complete on every screen.

---

## Phase 4: User Story 2 - Collapsible navigation panel (Priority: P1)

**Goal**: the navigation panel collapses to icons, keeps its state and loses nothing.

**Independent test**: collapse, expand and reload at 1280 px with mouse and keyboard on every screen; repeat at 768 and 375 px.

### Tests first

- [X] T027 [P] [US2] Extend `apps/web/tests/unit/routes.test.ts`: detail pages and tab addresses resolve to their destination, `/panel-x` does not match `/panel`, every destination has its own icon
- [X] T028 [P] [US2] Write `apps/web/tests/e2e/nav-collapse.spec.ts`: state before first paint after reload, at least 160 px more content, change within 0.3 s, filters, scroll, focus and unsaved entries kept, no new data request, labels on focus and Escape, 44 px targets, reduced motion, drawer below 1024 px without touching the saved state

### Implementation

- [X] T029 [P] [US2] Set `data-nav` from `mmi.ui.nav` in `apps/web/public/theme-init.js`, with `expanded` for any other value
- [X] T030 [P] [US2] Match the nearest parent path in `findItem` and give `carga-local` its own icon in `apps/web/src/app/routes.ts` and `apps/web/src/ui/icons/paths.ts`
- [X] T031 [US2] Add the toggle, isotype, group lines, labels on hover and focus, and `aria-current` on child pages in `apps/web/src/app/Navigation.tsx` and `apps/web/src/app/AppShell.tsx`
- [X] T032 [US2] Add the collapsed width, label fade and reduced-motion rules in `apps/web/src/styles/shell.css`, and the toggle texts in `apps/web/src/i18n/es-ES.json`

**Checkpoint**: navigation works in both states.

---

## Phase 5: User Story 3 - Settings organised in tabs (Priority: P1)

**Goal**: Configuración and Administración open on tabs with their own address.

**Independent test**: with each role, open every tab with mouse, keyboard and link; reload, go back, and leave with unsaved changes.

### Tests first

- [X] T033 [P] [US3] Write `apps/web/tests/unit/tab-routes.test.tsx`: old addresses redirect to the first permitted tab, unknown and forbidden tabs show the message and way back, tab roles match the present permissions
- [X] T034 [P] [US3] Write `apps/web/tests/e2e/settings-tabs.spec.ts`: links, reload, back, keyboard, unsaved changes (keep and discard), one failing tab while the others work, no sideways page scroll at 375 px
- [X] T035 [P] [US3] Extend `services/api-bff/tests/test_policies_011.py`: `section` returns only that section and calls only its service; without it the answer is unchanged; an unknown value gives 422

### Implementation

- [X] T036 [US3] Add the optional `section` parameter to `/policy-console` in `services/api-bff/src/routes/policies.py`
- [X] T037 [US3] Define the tabs of both screens (id, label, roles, order) in `apps/web/src/app/routes.ts` and the nested routes and redirects in `apps/web/src/app/App.tsx`
- [X] T038 [US3] Replace the button list with `Tabs` in `apps/web/src/features/policies/PoliciesScreen.tsx`; each tab loads, fails and retries its own section and keeps `UnsavedChangesPrompt`
- [X] T039 [US3] Create `apps/web/src/features/admin/AdminScreen.tsx` with the tabs `estado` (AdminStatusScreen, OpsCards), `alertas` (AlertsPanel, QueuePanel), `usuarios` (RolesScreen) and `registro` (AuditScreen), keeping the admin check
- [X] T040 [US3] Update internal links to both screens, add the tabs to `apps/web/src/app/CommandPalette.tsx` and adapt `apps/web/tests/e2e/policies.spec.ts`, `admin-ops.spec.ts`, `admin-status.spec.ts`, `safety-stock.spec.ts` and `apps/web/tests/unit/PoliciesScreen.test.tsx` to the new addresses

**Checkpoint**: every setting has a link.

---

## Phase 6: User Story 4 - Explore very large tables without waiting (Priority: P1)

**Goal**: search, filter, sort and page over the complete list, with honest counts.

**Independent test**: with the large dataset, compare each list with an independent calculation and measure SC-004.

### Contracts and data

- [X] T041 [US4] Add `page_info.v1` and the new page schemas of contracts/paged-lists-api.md to `packages/contracts/dto/`, add the optional `page_info` and `reachable` to the schemas of the extended endpoints, generate the models and add contract tests in `packages/contracts/tests/test_page_schemas.py`
- [X] T042 [US4] Register the new schemas and endpoints in `docs/architecture/integration/contract-matrix.json`, refresh `packages/contracts/baseline/` with `packages/contracts/tools/update_baseline.py` and run `python -m gates run` from `scripts/`
- [X] T043 [P] [US4] Create `packages/testing/src/generator/large.py` (10,000 products, 50,000 audit entries, 1,096 days, fixed seed) with its test in `packages/testing/tests/test_generator_large.py`, and a `--large` option in `scripts/live-stack/seed.py` covered by `scripts/tests/test_live_stack_seed.py`

### Tests first

- [X] T044 [P] [US4] Write `packages/contracts/tests/test_paging.py` for the helper: accents, case, allow-listed sort, no value and unlimited last in both directions, SKU ties, decimal order, page clamping, `version` and `changed`
- [X] T045 [P] [US4] Write `services/inventory-service/tests/test_paged_lists.py` for alerts, review, sync problems, portfolio and the products behind a figure: results equal an independent calculation, answers without the new parameters are unchanged, a role without cost access gets no amount, no cost sort and SKU order for money figures; locally loaded data keeps its label and is never mixed with ERP data; the stockout card, the severity counts and the alert list agree for every Panel filter (FR-026)
- [X] T046 [P] [US4] Write `services/procurement-service/tests/test_paged_lists.py` for costs, updates, suppliers, supplier products, review items, proposal lines, scenario lines and special orders, with the same checks, totals unchanged under `lines=none`, blocked customers absent from results and counts, and locally loaded data labelled and not mixed
- [X] T047 [P] [US4] Write `services/forecast-service/tests/test_quarantine_page.py`: every quarantined row can be reached and the counts match
- [X] T048 [P] [US4] Write `services/api-bff/tests/test_paged_routes.py`: roles, refused parameters, no ERP ids, access audit pages that stay fixed while entries arrive, policy history total and last reachable page, refusals from the gateway included
- [X] T049 [P] [US4] Extend `apps/web/tests/unit/ui/DataTable.test.tsx` and write `apps/web/tests/unit/ui/useTableView.test.tsx`: numbered pages, rows per page, columns, counts, address in and out, ignored values, last request wins, previous rows kept while updating, memory-only search
- [X] T050 [P] [US4] Write `apps/web/tests/e2e/large-tables.spec.ts`: sort over all records, pills, no-match message, back and shared link, changed list notice, hidden columns, customer search absent from address, history and storage, viewer link with a cost sort, expired session while filtering, exports unaffected by hidden columns

### Implementation

- [X] T051 [US4] Create `packages/contracts/python/mmi_common/paging.py` (research R5, R8; data-model.md, "Ordering")
- [X] T052 [P] [US4] Add `GET /risk/page` with counts by severity and all the Panel filters, and paging of `/review` and `/sync-issues`, in `services/inventory-service/src/api/routes.py`
- [X] T053 [P] [US4] Add search, version and cost-safe order to `services/inventory-service/src/dashboard/drilldown.py`, `services/inventory-service/src/api/dashboard.py`, `services/inventory-service/src/quality/portfolio.py` and `services/inventory-service/src/api/quality.py`
- [X] T054 [P] [US4] Add `/costs/page` and `/cost-writes/page` in `services/procurement-service/src/api/costs.py`
- [X] T055 [P] [US4] Add `/suppliers/page`, `/suppliers/{id}/links/page` and `/suppliers/review-items/page` in `services/procurement-service/src/api/suppliers.py`, without one query per row
- [X] T056 [P] [US4] Add paged lines and `lines=none` in `services/procurement-service/src/api/proposals.py` and `services/procurement-service/src/api/scenarios.py`
- [X] T057 [P] [US4] Add sort, page size and page information to `services/procurement-service/src/special_orders/states.py` and `services/procurement-service/src/api/special_orders.py`
- [X] T058 [P] [US4] Page the quarantine in `services/forecast-service/src/imports_api.py`, and add `total` and the higher limit to the policy history of `services/forecast-service/src/api.py`, `services/inventory-service/src/api/demand_rules.py` and `services/procurement-service/src/api/policies.py`
- [X] T059 [P] [US4] Page the review and difference lists in `packages/testing/src/export_loader/app.py`, with tests in `packages/testing/tests/export_loader/test_paged_lists.py`
- [X] T060 [US4] Add the page and count queries of the access audit and a filtered read of refusals in `services/api-bff/src/db/roles.py` and `services/api-bff/src/routes/admin_audit.py`
- [X] T061 [US4] Add the new and extended routes in `services/api-bff/src/routes/` (`api.py`, `dashboard.py`, `quality.py`, `suppliers.py`, `scenarios.py`, `imports.py`, `special_orders.py`, `policies.py`, `local_load.py`), literal paths first, and run `services/api-bff/tests/test_gateway_matrix.py` and `test_gateway_composition.py`
- [X] T062 [US4] Create `apps/web/src/ui/useTableView.ts` (research R4) and add the client methods and types in `apps/web/src/api/client.ts`
- [X] T063 [US4] Extend `apps/web/src/ui/DataTable.tsx` with toolbar search, counts, column choice, rows per page, numbered pages, service mode, updating state and shortened text (contracts/ui-patterns.md section 5)
- [X] T064 [P] [US4] Move the Panel lists to service mode in `apps/web/src/features/dashboard/DashboardScreen.tsx` and `DrillDownPanel.tsx`, with `risks=none` for the overview
- [X] T065 [P] [US4] Move the lists in `apps/web/src/features/quality/`, `costs/` and `suppliers/` to service mode; `SupplierReview.tsx` becomes a table
- [X] T066 [P] [US4] Move the lists in `apps/web/src/features/proposals/`, `scenarios/` and `orders/` to service mode; the Pedidos search text stays in memory
- [X] T067 [P] [US4] Move the lists in `apps/web/src/features/imports/`, `localload/`, `admin/AuditScreen.tsx` and `policies/PolicyAudit.tsx` to service mode; staff ids stay in memory
- [X] T068 [US4] Remove the silent cuts in `apps/web/src/features/admin/AdminStatusScreen.tsx`, `apps/web/src/features/imports/ImportScreen.tsx` and `apps/web/src/features/suppliers/BulkAssign.tsx`, and move the remaining plain data tables of contracts/list-register.md to `DataTable`
- [X] T069 [US4] Write `apps/web/tests/unit/list-register.test.ts`: every `DataTable` has an id present in contracts/list-register.md, and no list is cut with `slice` outside the table
- [X] T070 [US4] Write `services/inventory-service/tests/test_paging_scale.py`, `services/procurement-service/tests/test_paging_scale.py` and `services/api-bff/tests/perf/test_audit_scale.py` with the large dataset; move search and sort to SQL for any list above 1 s

**Checkpoint**: every list is complete, fast and shareable.

---

## Phase 7: User Story 5 - Charts that explain large histories (Priority: P2)

**Goal**: three years of history read at a glance and explored by period.

**Independent test**: with three years of synthetic days, check period, values, peaks, table and drill-down of each chart against the source.

### Tests first

- [X] T071 [P] [US5] Write `apps/web/tests/unit/chart-bucketing.test.ts`: over random synthetic series, the lowest and highest day and every stockout day survive each grouping; days without data are gaps; stock value stays decimal text; week and month limits; automatic grouping
- [X] T072 [P] [US5] Extend `services/inventory-service/tests/test_dashboard_trend_range.py`, `test_dashboard_filters.py` and `test_dashboard_series.py`: 1,096 days accepted, 1,097 refused, and the grouped query equals the sum of the rows
- [X] T073 [P] [US5] Write `apps/web/tests/e2e/charts-explore.spec.ts`: period by mouse, touch and keyboard, full view, granularity, legend, "Hoy", exact values by keyboard, table for the same period, drill-down, previous chart kept in place and marked while updating, no data and no forecast reasons, viewer without values

### Implementation

- [X] T074 [US5] Raise the range limits to 1,096 days in `services/inventory-service/src/dashboard/filters.py` and `drilldown.py`, and group by day in SQL in `demand_trend` of `services/inventory-service/src/dashboard/kpis.py`
- [X] T075 [P] [US5] Create `apps/web/src/features/dashboard/charts/bucketing.ts` (data-model.md, "Chart point and group")
- [X] T076 [P] [US5] Create `apps/web/src/features/dashboard/charts/PeriodSelector.tsx` with two native range inputs and "Ver todo"
- [X] T077 [US5] Create `apps/web/src/features/dashboard/charts/TimeSeriesChart.tsx`: solid, dashed and band series, "Hoy", legend, granularity, keyboard points, stockout marks, stated grouping, and the previous chart kept while updating (FR-045)
- [X] T078 [US5] Use the new charts in `DashboardScreen.tsx`, `SkuDetailPage.tsx` and `charts/ChartsSection.tsx` of `apps/web/src/features/dashboard/`, and the shared `DataTable` in `ChartWithTable.tsx`
- [X] T079 [US5] Add the chart texts to `apps/web/src/i18n/es-ES.json` and run `npm run check:bundle` in `apps/web`; the charts chunk stays at most 160 kB
- [X] T080 [US5] Extend `services/inventory-service/tests/test_dashboard_scale.py` and `apps/web/tests/e2e/dashboard-perf.spec.ts` with three years of days (SC-005)

**Checkpoint**: charts explain long histories without hiding peaks.

---

## Phase 8: User Story 6 - Find a product from anywhere (Priority: P3)

**Goal**: the header search finds screens and products.

**Independent test**: from three screens, open a synthetic product by SKU and by part of its name with the keyboard only.

### Tests first

- [X] T081 [P] [US6] Write `services/inventory-service/tests/test_product_search.py` and `services/api-bff/tests/test_product_search.py`: SKU and name with accents, 3 characters at least, 20 products at most with the number of matches, locally loaded products labelled and not mixed with ERP ones, no ERP id, shop-only refused
- [X] T082 [P] [US6] Extend `apps/web/tests/unit/CommandPalette.test.tsx`: two groups, last request wins, no match and failure told apart, screens still shown, shop-only without products

### Implementation

- [X] T083 [US6] Add `packages/contracts/dto/product_search.v1.schema.json`, generate the models and register both endpoints in `docs/architecture/integration/contract-matrix.json`
- [X] T084 [US6] Implement `GET /products/search` in `services/inventory-service/src/api/routes.py`, declared before the routes with a SKU, and forward it in `services/api-bff/src/routes/api.py`
- [X] T085 [US6] Add products to `apps/web/src/app/CommandPalette.tsx`, the visible search button in `apps/web/src/app/AppShell.tsx` and the texts in `apps/web/src/i18n/es-ES.json`

**Checkpoint**: all stories complete.

---

## Phase 9: Polish and release checks

- [X] T086 [P] Extend `apps/web/tests/e2e/touch-targets.spec.ts`, `responsive.spec.ts` and `no-third-party.spec.ts` to the new tabs, tables and charts
- [X] T087 [P] Record the differences with the earlier design in `specs/003-modern-frontend-ui/` with a note that links to R14 of `specs/023-stitch-ui-upgrade/research.md`
- [X] T088 Write `apps/web/tests/live/large-data.spec.ts` and run it against the live stack with `--large`, measuring SC-004 and SC-005 for every service list and chart
- [X] T089 Run every step of `specs/023-stitch-ui-upgrade/quickstart.md`, all service, contract and web suites, and `python -m gates run` from `scripts/`
- [ ] T090 Prepare the review with synthetic screenshots of every screen in both appearances and the checklist of contracts/ui-patterns.md, and record the owner's decision on the five screens of SC-001 in `specs/023-stitch-ui-upgrade/checklists/visual-review.md` (needs the owner)
- [ ] T091 Run the three tasks of SC-003 with team members on synthetic data and record the counts, without names, in `specs/023-stitch-ui-upgrade/checklists/visual-review.md` (needs the team)

---

## Dependencies and order

- Phase 1, then Phase 2, before any story.
- US1 comes first: it restyles the files the other stories edit. US2 and US3 need Phase 2 only, but follow US1 to avoid editing the same screens twice.
- US4: T041 and T042, then its tests, then T051, then the services (T052 to T060), the gateway (T061), the table (T062, T063), the screens (T064 to T068), and the checks (T069, T070).
- US5 needs T063 for its tables and T017 for the product page. T043 supplies the large dataset.
- US6 needs T051 for the search rules.
- Phase 9 follows the stories that are being released.

### Parallel examples

- **US1**: T010 to T013 together; after T014 and T015, T020 to T024 by screen.
- **US2**: T027 and T028 together; T029 and T030 together.
- **US3**: T033, T034 and T035 together.
- **US4**: T044 to T050 together; T052 to T059 by service; T064 to T067 by screen.
- **US5**: T071 to T073 together; T075 and T076 together.
- **US6**: T081 and T082 together.

## Implementation strategy

1. **First release (MVP)**: Phases 1 to 4, look and navigation. It answers the main request, and its only service change is one read for the product page.
2. **Second**: US3, tabs.
3. **Third**: US4, by service: contracts and helper, then inventory, procurement, forecast and gateway lists. A screen moves only when its service is ready.
4. **Fourth**: US5 and US6.

Each release passes its story's checks, the existing suites and, if contracts changed, the gates.

## Phase 10: Convergence

- [X] T092 Keep a half-typed supplier order when another supplier tab is opened, in `apps/web/src/features/proposals/ProposalDetail.tsx`, per FR-011 (contradicts)
- [X] T093 Ask before losing alert thresholds (`features/admin/AlertsPanel.tsx`) and the weekly budget (`features/policies/PurchasingSection.tsx`), and stop asking after a saved rule (`DemandSection.tsx`), per FR-011 (partial)
- [X] T094 Show amounts and counts in Spanish format on the axis and tooltip of the bar charts, in `features/dashboard/charts/AnalyticChart.tsx`, per FR-031 (contradicts)
- [X] T095 Make the bars of the bar charts readable with the keyboard, per US5/AC4 (partial)
- [X] T096 Keep the highlighted result of the search in view, in `apps/web/src/app/CommandPalette.tsx`, per FR-027 (partial)
- [X] T097 Offer a retry when a panel of a tab fails (`OpsCards`, `AlertsPanel`, `QueuePanel`, `RolesScreen`, override queue of `SafetyStockSection`), per FR-012 (partial)
- [X] T098 Give the product page and the unknown address the page header with trail and title, per FR-003 (partial)
- [X] T099 Label a locally loaded product on its page and in its chart: optional `origin` in the product answer, contract first, per the edge case on local data (contradicts)
- [X] T100 Mark the open tab, the current destination and the highlighted result in high-contrast mode, per FR-039 and the edge case on contrast (missing)
- [X] T101 Correct dates and ranges of the charts: product history of at most 1,096 days at any hour, "Hoy" also without a forecast, Panel ranges outside 7 to 1,096 days treated as ignored, own text for a forecast not shown because the range is in the past, per FR-021 and FR-022 (partial)
- [X] T102 Format the remaining bare numbers and audit codes in Spanish and remove the ERP movement id from Calidad, per FR-029 and FR-031 (partial)
- [X] T103 Mark the ABC/XYZ matrix and the weekly budget as updating, per FR-045 (partial)
- [X] T104 Close the label of the collapse button with Escape, per contracts/ui-patterns.md section 3 (partial)
- [X] T105 Leave out of the product search what the product page cannot open, per US6/AC2 (partial)
- [X] T106 Keep codes and amounts on one line, controls inside their panel and each export inside its chart, per FR-005 (partial)
- [X] T107 Export from the access audit the same days that the table shows, in `apps/web/src/api/client.ts`, per FR-018 (contradicts)
- [X] T108 Show every model run, stock change, import job, saved scenario and closed alert, or say how many of the total are shown, per FR-018 and contracts/list-register.md (contradicts)
- [X] T109 Keep in the address which proposal, scenario, supplier, portfolio group and quarantined dataset a list belongs to, per FR-019 (partial)
- [X] T110 Filter the lines of a proposal by exact SKU in the service, per FR-018 (partial)
- [X] T111 Load only identifiers and names of suppliers for the selectors, or record why the full list is needed, per FR-015 (partial)
- [X] T112 Name in the notice a filter of a shared link that no longer exists, in `apps/web/src/ui/useTableView.ts`, per the edge case on shared links (partial)
- [X] T113 Accept a one-character search in the special orders as before, per FR-035 (contradicts)

## Phase 11: Convergence

- [X] T114 Do not offer another supplier's order while one is half typed, in `apps/web/src/features/proposals/ProposalDetail.tsx`, per FR-011 (partial)
- [X] T115 Keep the header and its actions when the address ends in a slash, in `apps/web/src/app/AppShell.tsx`, per FR-003 and FR-005 (contradicts)
- [X] T116 Send a one-character search from Pedidos, in `apps/web/src/ui/useTableView.ts`, per FR-035 (partial)
- [X] T117 Open the set-aside rows of any dataset from the list of datasets, also after a background validation, in `features/imports/ImportScreen.tsx`, per FR-018 (missing)
- [X] T118 Name unknown parameters and values also on screens where every table has a prefix, per the edge case on shared links (partial)
- [X] T119 Format the remaining bare numbers, booleans and reason codes in Spanish, per FR-031 (partial)
- [X] T120 Follow the address when it changes and ignore late answers, in `ProposalsScreen.tsx` and `ScenariosScreen.tsx`, per FR-019 (partial)
- [X] T121 One main title and a trail on every unknown address, in `AppShell.tsx` and `NotFound.tsx`, per FR-003 (partial)
- [X] T122 Label a locally loaded product also in the product detail of the Panel, per the edge case on local data (partial)
- [X] T123 State the number of rows of the paged chart table, in `apps/web/src/ui/DataTable.tsx`, per FR-018 (partial)
- [X] T124 Draw the forecast of a product without sales, in `features/dashboard/DemandChart.tsx`, per FR-021 (partial)
- [X] T125 Count the Panel ranges with the day of the shop, per FR-021 (partial)
- [X] T126 Never show a supplier id in place of its name, on the product page, Escenarios and the spend card, per FR-029 (partial)
- [X] T127 Format the counts of the data-trust notice, in `features/dashboard/TrustBanner.tsx`, per FR-031 (partial)

## Phase 12: Convergence

- [X] T128 Never show the id of a supplier or warehouse whose name is not known in the filters and panels of the Panel, in `features/dashboard/DashboardScreen.tsx`, per FR-029 (partial)
- [X] T129 Follow the address for the open supplier, asking first when its terms are half typed, in `features/suppliers/SuppliersScreen.tsx` and `ui/UnsavedChangesPrompt.tsx`, per FR-019 (partial)
- [X] T130 Follow the address in the portfolio view and name an unknown group, in `features/quality/PortfolioView.tsx`, per FR-019 and the edge case on shared links (partial)
- [X] T131 Format the limits of the forecast parameters, tab counts, anomaly values and differences of the local load; keep an audit entry number as it is, per FR-031 (partial)
- [X] T132 Return every product of a policy preview, dataset comparison and the role queue, without a silent cut, per FR-018 (partial)
- [X] T133 Keep the half-typed quantities of the other lines when one line of a proposal is saved or its save fails, in `features/proposals/ProposalDetail.tsx`, per FR-011 (partial)
- [X] T134 Remove what nothing uses: the warehouse filter of a product's demand and the fallback for a missing `total` in the gateway, and the old settings column styles, per the review of unneeded code (unrequested)

## Phase 13: Convergence

- [X] T135 Never keep the terms or the exception of one supplier on screen, or save them, under another one: a failed or late answer included, in `features/suppliers/SuppliersScreen.tsx` per FR-019 (contradicts)
- [X] T136 Keep half-typed quantities when a save and the reload after it both fail, and ask only once when the menu opens the proposals again, in `features/proposals/ProposalsScreen.tsx` per FR-011 (partial)
- [X] T137 Keep half-typed terms while a supplier form is open, ask before a supplier form with edits is left, and ask also when the whole supplier list failed to load, in `features/suppliers/` per FR-011 (partial)
- [X] T138 List every forecast run in "Trabajos y colas", not the last 10; the alerts keep looking at the last ones, in `services/api-bff/src/routes/admin_ops.py` per FR-018 (partial)
- [X] T139 Name the excluded movement types in Spanish and format the counts of the quality summary, in `features/quality/QualitySummary.tsx` per FR-031 (partial)
- [X] T140 Show the unsaved-changes question on the page itself, so that a hidden form can still ask it, in `ui/UnsavedChangesPrompt.tsx` per FR-011 (partial)
- [X] T141 Close the supplier form, the deactivation question and its error when another supplier opens, and ignore a late preview for the previous one, in `features/suppliers/SuppliersScreen.tsx` per FR-019 (contradicts)
- [X] T142 Read the open proposal again on "Reintentar", in `features/proposals/ProposalsScreen.tsx` per FR-011 (partial)
- [X] T143 Never open the deactivation question behind a form; a save that ends after its form was left closes no other form and tells its failure; a table filter does not close the open supplier when the whole list failed, in `features/suppliers/` per FR-011 (partial)
- [X] T144 Do not show the failed reload of one proposal over another, in `features/proposals/ProposalsScreen.tsx` per FR-011 (partial)
- [X] T145 Refresh the database statistics at the end of the large synthetic load, so that the times of SC-004 hold from the first minute, in `scripts/live-stack/seed.py` per SC-004 (partial)
- [X] T146 Keep the newest copy of the open supplier after a save, a deactivation or a reactivation when the whole list failed to load, in `features/suppliers/SuppliersScreen.tsx` per FR-011 (partial)

# Research: Stitch Look, Tabbed Settings and Large-Data Tables and Charts

Each entry gives the decision, the reason and what was rejected. No open clarification remains.

## R1 Bringing the Stitch look into the code

**Decision**: change token values and shared components, not screens one by one. Patterns and measured values are recorded in [contracts/ui-patterns.md](contracts/ui-patterns.md). The repository names the Stitch project by title only and holds no export, screenshot or sample text from it.

**Rationale**: all screens already read `tokens.css` and the shared components, so one change reaches everything and no screen stays half converted (FR-005). The generated Stitch markup carries English labels, sample names and a different styling system.

**Alternatives**: copying the generated markup; adding a component library. Both add weight and a second visual system.

## R2 Collapsible navigation

**Decision**: the state is a `data-nav` attribute on the root element, set by the existing `theme-init.js` before first paint and kept in `mmi.ui.nav`. CSS changes `--mmi-rail-width` from 16rem to 4.5rem. The width changes at once; only the labels fade, for 120 ms, and not at all with reduced motion. A destination is current when the address equals its path or starts with the path and a slash.

**Rationale**: the script already prevents a flash of the wrong appearance and satisfies the content security policy. 16rem to 4.5rem frees 184 px (SC-010 asks for 160). Animating the width would lay out large tables on every frame. The content is not re-mounted, so filters, scroll and entries stay.

**Alternatives**: React state only (visible jump on load); an animated width; a resizable edge (out of scope).

## R3 Tabs with an address

**Decision**: nested paths `/configuracion/:tab` and `/administracion/:tab`. The old addresses redirect to the first permitted tab, replacing the history entry. One shared `Tabs` component follows the ARIA tabs pattern with manual activation: arrows move focus, Enter or Space opens.

`GET /api/policy-console` gains an optional `section` parameter, so each settings tab loads and retries alone.

**Rationale**: reload, sharing and "back" come from the router. The existing `UnsavedChangesPrompt` already blocks path changes, so leaving a tab with unsaved changes needs no new mechanism. Manual activation avoids a load and a prompt on every arrow key.

**Alternatives**: a query parameter (weaker separation from table parameters); automatic activation.

## R4 Where the state of a table lives

**Decision**: a `useTableView` hook keeps search, filters, sort and page in the page address with Spanish names (`buscar`, `orden`, `sentido`, `pagina`), prefixed with the table id when a screen has several tables. Typing replaces the history entry; other changes add one. Rows per page and visible columns are display preferences, kept per table in the browser. Unknown or forbidden values are dropped and named in a notice, as `useDashboardFilters` already does.

In Pedidos the search text can be a customer name, so it stays in memory only: never in the address, the history or stored preferences. Service access logs already drop the query string.

**Alternatives**: a table library or state library (a dependency for behaviour the app mostly has); keeping the state in memory (not shareable).

## R5 Search, filter, sort and page in the owning service

**Decision**: a helper `mmi_common/paging.py` takes the rows a service already builds and applies search, filter, sort, count and page. Only the rows of the page are turned into the response. Lists that live in one table and only grow (the access audit) page in SQL instead.

Rules, the same everywhere:

- Search ignores case and accents and matches part of the SKU or name.
- Sort keys come from an allow-list; anything else is refused with `request_invalid`.
- Records without a value go last in both directions, after them unlimited stock; ties are broken by SKU, then by an internal key that is never returned.
- Amounts are compared as `Decimal`.

**Rationale**: risk, coverage and cost status are computed in Python from several tables, so SQL sorting would need a second version of business rules. 10,000 products fit in memory. The scale tests decide: a list that misses one second moves its search and sort to SQL.

**Alternatives**: a search engine or analytical database (cost, always on, against FR-034); materialised tables per list (migrations and staleness).

## R6 Contracts

**Decision**: a small `page_info.v1` holds `total`, `total_all`, `page`, `page_size`, `sort`, `order`, `version` and `changed`.

- Endpoints that already answer with an object gain optional parameters and an optional `page_info`. Without the new parameters they answer as today.
- Endpoints that answer with a bare array (`/costs`, `/cost-writes`, `/risk`, `/suppliers`, links, review items) keep it and get a sibling `/page` endpoint with its own `v1` schema.
- Proposal and scenario detail accept `lines=none`, and their lines get a paged read.
- `/api/dashboard/overview` accepts `risks=none`, so the Panel does not download every alert.

**Rationale**: only added optional properties count as compatible in this repository. No consumer breaks, and web and services can be released separately.

**Alternatives**: `v2` of each list with `v1` deprecated (more work for the same result); changing the arrays in place (breaking).

## R7 Roles and costs

**Decision**: each new read uses the role check and field visibility of the read it extends, so every role sees what it saw before (FR-028). Where costs are hidden from a role today (Panel, product page, the products behind a figure), amounts are also excluded from sort keys, filters, default order, chart data and page information: those rows are ordered by SKU. The web drops a cost sort from a shared link and says so; the service refuses it.

Costes, Proveedores and Propuestas keep their present permissions, as the owner confirmed on 2026-12-25. Narrowing them would change role permissions, which this feature must not do.

## R8 Lists that change while someone pages

**Decision**: `version` is a short hash of the ordered keys of all matching rows. The browser sends it back when it changes page; if it no longer matches, the answer carries `changed: true` and the table shows a notice with a refresh action. For the access audit the version is the newest entry id at the first page, and later pages read up to that id, so new entries never shift the pages.

**Rationale**: no server state and no locks, and a change is never silent.

**Alternatives**: cursors (no numbered pages, which FR-014 asks for); server-side snapshots (storage and expiry).

## R9 Charts over long histories

**Decision**:

- The range limit of the dashboard filters rises from 730 to 1,096 days, so three years can be requested. The default stays at 60 days and the minimum at 7.
- `demand_trend` groups by day in SQL instead of reading every row, with the same result.
- The product page has only totals today. A new read returns the same daily series, with forecast, for one SKU, using the same functions with the scope of one product.
- The browser receives daily points (at most 1,096) and groups them by day, week or month. A group shows the mean of its days that have data, a band from its lowest to its highest day, and a mark when any of its days had a stockout. Weeks and months therefore use the same scale as days and as the daily forecast. Stock value shows the last value of the group and its lowest and highest; no amount is added in the browser.
- Automatic grouping: days up to 92 visible days, weeks up to 731, months above. The user can change it; days are offered up to 366 visible days.
- The period is chosen with two native range inputs under the chart plus a "ver todo" button.
- ABC/XYZ becomes an HTML table of nine cells with printed values.
- "Hoy" is a Recharts `ReferenceLine`.

**Rationale**: grouping by sum would hide the peaks that FR-023 protects. Native range inputs work with mouse, touch and keyboard without extra code; a second chart library would load beside the first one. Baseline before the feature, measured on 2026-12-25 (T001): JavaScript 300.5 kB gzip of 350 kB, charts chunk 105.6 kB of 160 kB. The Stitch reference still held the ten screens and the dark values of the contract (T002).

**Alternatives**: Recharts `Brush` (weight, weaker keyboard and touch support); a canvas chart library; min/max sampling without grouping (does not state days, weeks or months).

## R10 Policy history from three services

**Decision**: the three services add `total` to `/policy-audit` and accept up to 5,000 rows per request. The gateway reads from each source the rows needed for the requested page, merges them by time and returns the real total. Pages beyond 5,000 rows per source are not offered: the screen says how many entries exist and asks for a narrower date range, which reaches the rest.

**Rationale**: policy changes are few; the 50,000 entries of SC-004 are mainly access audit, which has its own paged read. The gateway's own refusals are filtered in SQL.

**Alternatives**: a merged audit store (new data flow between services); time cursors (no numbered pages).

## R11 Product search

**Decision**: `GET /api/products/search?q=` for office roles, served by inventory from the synced catalogue: at least 3 characters, at most 20 products with SKU and name, plus the number of matches. The command palette shows screens and products in two groups; products open `/panel/skus/:sku`. The header gets a visible search button that opens the palette. Shop-only users get screens only.

**Rationale**: the existing special-order lookup belongs to order roles and to another service.

## R12 Which lists page in the service

**Decision**: lists that can exceed 200 records are paged in the service; the rest stay in the browser. [contracts/list-register.md](contracts/list-register.md) names every list and its mode. Three previews (bulk assignment, supplier import, column mapping) are answers to a file or selection the user has just sent, not stored records; they stay in the browser, with the complete count and every row reachable.

## R13 Large synthetic dataset

**Decision**: `packages/testing/src/generator/large.py` builds 10,000 products, 50,000 audit entries and 1,096 days of demand with a fixed seed. Scale tests load it into a throwaway database, and the live stack can load it with a new option of `scripts/live-stack/seed.py`, which already refuses other hosts and non-empty databases. The generated data is not committed.

**Independent results**: tests compare each list with a plain Python calculation over the generated rows, not with the helper under test (SC-006).

## R14 Reconciling earlier visual decisions

Feature 003's design document stays valid where it matches Stitch. Differences: the navigation can collapse; dark appearance uses the Stitch dark panels and cyan accent instead of Azul Noche and Turquesa; ABC/XYZ is a matrix; the Panel groups its blocks in wide and narrow columns.

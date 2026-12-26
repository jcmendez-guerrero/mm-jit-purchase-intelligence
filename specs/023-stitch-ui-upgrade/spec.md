# Feature Specification: Stitch Look, Tabbed Settings and Large-Data Tables and Charts

**Feature Branch**: `claude/zealous-grothendieck-f53329`

**Created**: 2026-12-25

**Status**: Draft

**Input**: User description: "upgrade the UI-UX to look as in stich and also apply any modern specification to show the screens, including tabs in configuration, a modern big data implementations on tables and grphs and so on"

## Context

The app has a shared visual system (feature 003), Spanish text and navigation (012), analytical charts (014) and a consistent layout (021). The owner has since designed the product in Stitch and wants the app to look like those designs, with settings organised in tabs, and with tables and charts that stay fast and readable when there is a lot of data.

This feature changes how screens look, how they are organised and how large lists and charts are explored. It does not change what the system calculates, decides, stores or sends to the ERP.

### Design reference

The only visual reference is the Stitch project **"MIGRATED COPY of Mundo Mascotix Design System"**, chosen by the owner on 2026-12-25. It holds five screens, each in light and dark. They were drawn for other Mundo Mascotix tools, so this feature takes their visual language and patterns, not their functions.

| Pattern in Stitch | Seen in | Applied to |
|---|---|---|
| Collapsible side navigation with grouped links; top bar with search, appearance switch and signed-in user | All screens | Every screen |
| Page header band: location trail, title, short status line, actions on the right | Inventario, Portal de Inicio | Every screen |
| Figure cards: label, icon tile, large figure, short note, progress bar | Inventario, Portal de Inicio | Panel, product detail page, Propuestas, Calidad, Administración |
| Filter panel: search, single-choice bar, filter pills and on/off filters | Inventario | Every large table |
| Data table: title with count, two-line cells, status pills, row actions, rows per page and numbered pages | Inventario | Every large table |
| Wide panel beside a narrow one, with a list of dated events and coloured alert boxes | Portal de Inicio | Panel, Administración, product detail page |
| Large dialog: fields on top, alert, table, and a fixed footer with totals and actions | Recepción de Albaranes | Reviews and confirmations that already exist, such as proposal, import and bulk assignment |
| Dark appearance: dark petrol background, slightly lighter panels, bright cyan accent, logo on a white plate | The five dark screens | Every screen |

When sources disagree, this order applies: accessibility rules, then the brand identity manual (its five colours, two typefaces and logo rules), then the Stitch screens, then the token sheet attached to the project. That sheet was generated automatically during the migration, and its greys, reds and greens do not match the screens.

One exception: in dark appearance the accent and panel colours follow the dark Stitch screens, although the bright cyan is not one of the manual's five colours. The light appearance uses the manual's colours unchanged.

The project has no screen for forecasts, the ABC/XYZ matrix, settings tabs or sign-in. Those are designed by analogy with the same patterns.

### What is not taken from Stitch

The mock-ups are a visual reference, not a list of functions. These elements are deliberately left out:

- Actions the project rules forbid or that do not exist: receiving goods, adjusting stock, blind counts, dispensing, point of sale, clinical records, appointments, supplier claims and returns, label printing.
- Controls with nothing behind them in this app: the site selector, the notification bell, and row or bulk actions that do not exist today. The bar for selected rows appears only where a bulk action already exists.
- Invented figures and claims: compliance and calibration seals, "live" indicators, temperatures, version labels, and any figure the system does not calculate.
- Sample content: product, laboratory, person and animal names, and prices.
- Defects in the mock-ups: English labels, "1,420" for thousands, 12-hour times, very small text, amber text with low contrast on white, and dark-appearance text or icons that cannot be read, as in the bar for selected rows.

### Current gaps

| Area | Today | Gap |
|---|---|---|
| Navigation panel | Always at full width on large windows; opens over the page on narrow ones | Cannot be collapsed; Importaciones and Carga local use the same icon; no destination is marked on the product detail page |
| Panel | Cards, charts and tables stacked in one long column | The Stitch pattern groups them: figures first, then a wide panel beside a narrow one |
| Configuración | Five sections chosen from a vertical list of buttons | Not presented as tabs; a section has no address, so it cannot be linked, reloaded or reached with "back" |
| Administración | Status, queue, alerts, roles and audit on one long page | Hard to find a task; no tabs |
| Tables | Two table styles; many lists load in full and are sorted and paged in the browser | No search in the table, no choice of columns, slower as data grows |
| Cut lists | The policy history shows the first 20 records without saying so; the import quarantine shows the first 50 and offers the rest only as a download | People may believe they see everything |
| Charts | Basic bars and lines with a table | No zoom or period selection on the chart, no "today" marker, ABC/XYZ shown as bars instead of a matrix |

### Out of scope

New calculations or purchasing rules; new writes to Siweb360; a new data platform or always-on service; a phone layout beyond what 012 already guarantees (375 px); other languages; the other Stitch projects, including the public website and the earlier MMI mock-ups; the clinical and point-of-sale functions shown in the reference project.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - The app looks like the Stitch design (Priority: P1)

A member of the team opens the app and recognises the approved design: the same header, side navigation, figure cards, panels, status pills and buttons on every screen, in the brand's colours and typefaces.

**Why this priority**: It is the main request, and the other stories are built from the same components.

**Independent Test**: Open every screen with synthetic data and compare it with the Stitch patterns it uses, following the table above and a review checklist, in light and dark appearance.

**Acceptance Scenarios**:

1. **Given** a signed-in buyer, **When** the Panel opens at 1280 px, **Then** it shows, in this order: page header with period and data age, a row of figure cards, demand and forecast beside the ABC/XYZ matrix, and replenishment alerts beside the weekly budget.
2. **Given** a weekly proposal, **When** it opens, **Then** its suppliers can be switched from a row of tabs with the number of lines in each, the supplier conditions appear as cards above the lines, and the total stays visible while the lines scroll.
3. **Given** a product detail page, **When** it opens, **Then** it shows the product heading, its key figures, demand and forecast beside the stock diagnosis, and its lots by expiry date.
4. **Given** a screen with content Stitch does not show, such as a forecast or settings tabs, **When** it opens beside the others, **Then** header, cards, tables, buttons and spacing follow the same rules.
5. **Given** a Stitch element listed under "What is not taken from Stitch", **When** any screen is reviewed, **Then** that element is not present.
6. **Given** the dark appearance, **When** any screen opens, **Then** it follows the dark Stitch screens and all its text and icons can be read.
7. **Given** any role, **When** the redesigned screens are used, **Then** the role sees and can do exactly what it could before.

---

### User Story 2 - Collapsible navigation panel (Priority: P1)

A buyer working with a wide table collapses the side navigation to a narrow strip of icons, gains room for the data, and still reaches any screen in one step. They expand it again when they want to read the names.

**Why this priority**: Requested explicitly, used in every session, and it gives large tables and charts the width they need.

**Independent Test**: At 1280 px, collapse and expand the navigation panel with mouse and keyboard, visit every screen in both states and reload. Repeat at 768 and 375 px, where the navigation panel opens over the page.

**Acceptance Scenarios**:

1. **Given** a first visit on a wide window, **When** the app opens, **Then** the navigation panel is expanded, with groups, icons and names.
2. **Given** the navigation panel is expanded, **When** the user activates its collapse button, **Then** it becomes a narrow strip of icons, the content uses the freed width, and the table's filters, scroll position and unsaved entries are kept.
3. **Given** the navigation panel is collapsed, **When** the user points at an icon or reaches it with the keyboard, **Then** the full name of the screen appears beside it, and choosing it opens the screen without expanding the navigation panel.
4. **Given** the navigation panel is collapsed, **When** the user looks at it, **Then** the current screen is marked by more than colour, the groups are still separated, and no two destinations share an icon.
5. **Given** either state, **When** the user changes screen, reloads or returns another day in the same browser, **Then** the navigation panel keeps that state from the first moment, without opening and closing by itself.
6. **Given** a product detail page or a settings tab, **When** it is open, **Then** the navigation panel marks the screen it belongs to.
7. **Given** a window narrower than 1024 px, **When** the user opens the navigation, **Then** it appears over the page with full names, closes on choosing a screen, on Escape or on touching outside, and returns focus to the button that opened it; the saved wide-window state does not change.
8. **Given** a screen-reader user, **When** they reach the collapse button, **Then** they hear its action and whether the navigation panel is expanded, and every icon is announced by its name.

---

### User Story 3 - Settings organised in tabs (Priority: P1)

A buyer or administrator opens Configuración, sees its sections as tabs, goes straight to the one needed and can share its link. Administración works the same way.

**Why this priority**: Requested explicitly, and it removes the longest pages in the app. It can be delivered alone.

**Independent Test**: With each role, open every tab with the mouse, the keyboard and its link; reload, go back, and try to leave with unsaved changes.

**Acceptance Scenarios**:

1. **Given** a buyer in Configuración, **When** the screen opens, **Then** the sections Compras, Stock de seguridad, Demanda y criticidad and Parámetros de previsión appear as a horizontal row of tabs with the current one marked, and an administrator also sees Auditoría de reglas.
2. **Given** an administrator in Administración, **When** the screen opens, **Then** its content is divided into the tabs Estado del sistema, Alertas y colas, Usuarios y roles and Registro de auditoría.
3. **Given** a tab is open, **When** the user reloads, shares the link or presses "back", **Then** the same tab, or the previous one for "back", is shown.
4. **Given** unsaved changes in a tab, **When** the user chooses another tab, **Then** they are asked whether to keep editing or discard, and nothing is lost silently.
5. **Given** a link to a tab the role may not use, or that does not exist, **When** it is opened, **Then** a Spanish message explains it and offers a way back.
6. **Given** a keyboard user on the row of tabs, **When** they use the arrow, Home and End keys, **Then** they move between tabs, and the selected tab and its content are announced.
7. **Given** a narrow window, **When** the tabs do not fit, **Then** every tab remains reachable and the page does not scroll sideways.
8. **Given** one section fails to load, **When** its tab is opened, **Then** the error and retry appear only there and the other tabs keep working.

---

### User Story 4 - Explore very large tables without waiting (Priority: P1)

A buyer looks for a few products among thousands. They search, filter and sort over the complete list, choose the columns they need, and always know how many records there are and how many they are seeing.

**Why this priority**: Finding the right products is daily work and gets slower as the catalogue and history grow.

**Independent Test**: Load the large synthetic dataset (SC-004), then search, filter, sort and page through each large list, comparing the results with an independent calculation over the full dataset.

**Acceptance Scenarios**:

1. **Given** a list of 10,000 products, **When** the user sorts by coverage, **Then** the order applies to all 10,000 and not only to the visible page.
2. **Given** a search text and two filters, **When** they are applied, **Then** the table shows the matching rows, the number of matches out of the total, and each active filter as a pill that can be removed.
3. **Given** a filtered and sorted table, **When** the user opens a product and goes back, or shares the link, **Then** the same search, filters, order and page are restored.
4. **Given** a table with many columns, **When** the user hides some, **Then** the choice is remembered on that browser, the identifying column cannot be hidden, and one action restores the default.
5. **Given** a list shows only part of the records, **When** it is displayed, **Then** it states how many exist and lets the user reach the rest.
6. **Given** a slow response, **When** the user changes the search again, **Then** only the results of the last search are shown.
7. **Given** a table of customer orders, **When** the user searches by customer, **Then** the text is not kept in the page address, the browser history or stored preferences.

---

### User Story 5 - Charts that explain large histories (Priority: P2)

A buyer studies demand over several years. They see the overall shape at once, select a period to look closer, read exact values, and go from a point to the products behind it.

**Why this priority**: It improves decisions, but the current charts already give the basic information.

**Independent Test**: With three years of synthetic daily data, check on each chart the period selection, exact values, peaks, table alternative and drill-down against the source data.

**Acceptance Scenarios**:

1. **Given** the demand and forecast chart, **When** it is shown, **Then** real demand, forecast and uncertainty band are distinguishable without relying on colour, and a marker labelled "Hoy" separates past from forecast.
2. **Given** three years of daily data, **When** the chart opens, **Then** it is readable and no peak or stockout visible in the data disappears because points were grouped; if points are grouped, the chart says how.
3. **Given** a chart over time, **When** the user selects a period with the mouse, by touch or with the keyboard, **Then** the chart shows that period in more detail and one action returns to the full view.
4. **Given** a point or bar, **When** the user points at it or reaches it with the keyboard, **Then** its exact value and date appear in Spanish format.
5. **Given** the ABC/XYZ classification, **When** it is shown, **Then** it is a three-by-three matrix with the number of products in each cell, plus the value for roles that may see costs, and each cell opens its products.
6. **Given** any chart, **When** the user asks for its table, **Then** the table holds the exact values for the same period and filters.
7. **Given** a series without data or without a forecast, **When** the chart is shown, **Then** it explains the reason instead of drawing zero.

---

### User Story 6 - Find a product from anywhere (Priority: P3)

As in the Stitch header, a user types part of a SKU or product name in the search box present on every screen and opens the product.

**Why this priority**: A useful shortcut, but products can already be reached from the Panel and lists.

**Independent Test**: From three different screens, find a synthetic product by SKU and by part of its name using only the keyboard.

**Acceptance Scenarios**:

1. **Given** any office screen, **When** the user types at least three characters, **Then** matching screens and products appear in separate groups, products with their SKU and name.
2. **Given** a chosen product, **When** the user confirms, **Then** its detail page opens.
3. **Given** no match, or a failed product search, **When** the results are shown, **Then** a Spanish message says which of the two happened, and matching screens still appear.
4. **Given** a shop-only user, **When** they use the search, **Then** they are offered only the destinations their role already allows.

---

### Edge Cases

- Data changes while the user pages through a list: rows must not be silently skipped or repeated; if the list has changed, the user is told and can refresh.
- A shared link holds a filter, column or period that no longer exists: the valid part is applied and a notice names what was ignored.
- A shared link is opened by a role without access to costs: cost columns, figures and cost ordering are absent, and the link does not reveal them.
- Very long product or supplier names, and very large amounts: shortened predictably with the full value available, without breaking the layout.
- Products whose stock is marked as unlimited in the ERP, or with unknown stock: shown as such, placed consistently when sorting, never as zero.
- Data loaded locally from exports: labelled, and never mixed with ERP data in a table or chart.
- 200% zoom, enlarged text, reduced motion and high contrast settings: everything remains usable.
- Stored preferences are damaged or from an earlier version: defaults are used without an error.
- The session expires while filtering or editing: the existing sign-in explanation is shown and no partial result is presented as complete.
- Printing or exporting: existing outputs are unaffected by hidden columns unless the export states that it follows the screen.

## Requirements *(mandatory)*

### Functional Requirements

**Look and layout**

- **FR-001**: Every screen MUST adopt the visual language of the Stitch reference: page header, figure cards, panels, tables, status pills, buttons, drawers and spacing, following the pattern table in this document.
- **FR-002**: Colours, typefaces, logo use and shapes MUST follow the order of precedence stated in the design reference.
- **FR-003**: Panel, Propuestas, the product detail page, Calidad and Administración MUST arrange their blocks as described in User Story 1 and the pattern table, using only information the system already has.
- **FR-004**: Elements listed under "What is not taken from Stitch" MUST NOT appear, and a Stitch block with no supporting data MUST be omitted rather than filled with sample or estimated content.
- **FR-005**: Shared components MUST have one appearance and behaviour across the app, and no screen may be released half converted.
- **FR-006**: The new look MUST work in light and dark appearance, the dark one following the dark Stitch screens.

**Navigation panel**

- **FR-037**: On windows of 1024 px or more, the navigation panel MUST switch between expanded (icon and name) and collapsed (icon only) with one visible button that stays in the same place, works with the keyboard and announces its state. It MUST be expanded by default.
- **FR-038**: The choice MUST be kept in that browser and applied before the navigation panel is first shown, with no visible jump.
- **FR-039**: When collapsed, each destination MUST show its full name on pointing and on keyboard focus, keep its accessible name, have an icon no other destination uses, and be at least 44 by 44 px. Group separation and the mark on the current screen MUST remain, and the mark MUST NOT rely on colour alone.
- **FR-040**: Collapsing or expanding MUST NOT reload data or lose filters, scroll position, focus or unsaved entries, and tables and charts MUST adapt to the new width. The movement MUST be brief and absent for users who prefer reduced motion.
- **FR-041**: Below 1024 px the navigation panel MUST open over the page with full names, and close on selection, Escape or a touch outside, returning focus to its button.
- **FR-042**: Pages inside a screen, such as a product detail page or a tab, MUST mark the destination they belong to. The navigation panel MUST show the same destinations, roles and order in both states, and the logo MUST change to the isotype when collapsed.

**Clarity and feedback**

- **FR-043**: Each screen MUST have at most one visually dominant action; other actions are secondary, and destructive ones are set apart.
- **FR-044**: Amounts and quantities in tables MUST be right-aligned with digits of equal width, so that they can be compared by column.
- **FR-045**: While a list or chart updates, the previous content MUST stay in place, marked as updating, without blank flashes or layout jumps.
- **FR-046**: A search or filter without results MUST name the active filters and offer to remove them.
- **FR-047**: Fixed headers, footers and bars MUST NOT hide the control that has keyboard focus.
- **FR-048**: Status pills MUST stay on one line; if a text has to be shortened, the full text MUST be available by mouse, touch and keyboard.

**Tabs**

- **FR-007**: Configuración MUST present its sections as horizontal tabs: Compras, Stock de seguridad, Demanda y criticidad, Parámetros de previsión and, for administrators, Auditoría de reglas.
- **FR-008**: Administración MUST be divided into the tabs Estado del sistema, Alertas y colas, Usuarios y roles and Registro de auditoría, keeping every existing function.
- **FR-009**: Each tab MUST have its own address that survives reload, sharing and browser back and forward; the existing addresses of both screens MUST keep working and open the first permitted tab.
- **FR-010**: Tabs MUST be shown only to roles allowed to use them; the server remains the authority on permissions.
- **FR-011**: Changing tab with unsaved changes MUST ask the user to keep editing or discard.
- **FR-012**: Each tab MUST load, fail and retry independently of the others.
- **FR-013**: All rows of tabs in the app MUST share the same look and keyboard behaviour.

**Large tables**

- **FR-014**: All data tables MUST use one shared table with sticky header, visible identifying column, sorting, density choice, total count, rows per page, numbered pages, and loading, empty and error states.
- **FR-015**: For lists that can exceed 200 records, search, filters and sorting MUST apply to the complete set of records the user may see, and only the rows needed for display may be sent to the browser.
- **FR-016**: Those lists MUST offer text search by SKU and name where products are listed, filters suited to their content, active filters as removable pills and an action to clear them all.
- **FR-017**: Users MUST be able to show and hide columns; the choice is kept per table in that browser, and the default can be restored.
- **FR-018**: Every list MUST state how many records match and how many exist, and MUST NOT cut results without saying so and offering a way to reach the rest; this includes the import quarantine and the policy history. The policy history may limit its pages to the 5,000 most recent changes of each source, if it says so and older changes can be reached by date.
- **FR-019**: Search, filters, sorting and page MUST be kept in the page address so a view can be shared and restored, except for personal data, which MUST NOT be placed in the address, the browser history, stored preferences or logs.
- **FR-020**: Sorting MUST be stable, and records with no value or with unlimited stock MUST have a defined, consistent position.

**Charts**

- **FR-021**: Demand and forecast MUST be shown together with the uncertainty band where one exists and a marker for the current day.
- **FR-022**: Charts over time MUST allow selecting a period and returning to the full view with mouse, touch and keyboard.
- **FR-023**: When a chart groups points to stay readable, it MUST preserve the highest and lowest values and stockout days, state the grouping, and keep exact values in its table.
- **FR-024**: ABC/XYZ MUST be shown as a three-by-three matrix whose cells print their values, do not depend on colour to be understood, and open the corresponding products.
- **FR-049**: Charts over time MUST state whether they show days, weeks or months and let the user change it. Real demand MUST be a solid line or bars and forecast a dashed line, with a legend beside the chart that shows or hides each series.
- **FR-025**: Every chart MUST keep its title, text summary, equivalent table, non-colour cues, drill-down, and loading, empty and error states.
- **FR-026**: Totals in charts, cards and tables for the same filters MUST agree, and the replenishment alerts MUST follow all the filters of the Panel, not only the warehouse; sums and percentages of money MUST be calculated by the service that owns the data and stay exact.

**Product search**

- **FR-027**: The search control present on every office screen MUST find screens and products by SKU or name, be fully usable with the keyboard, and respect the user's role.

**Rules that stay in force**

- **FR-028**: The feature MUST NOT change calculations, purchasing or approval rules, separation of duties, second-factor checks, auditing or role permissions, and MUST NOT add or change any request to Siweb360.
- **FR-029**: Products MUST be identified to users by SKU only; internal ERP identifiers and free-text notes MUST NOT be shown or placed in addresses, preferences or logs.
- **FR-030**: Where costs are hidden from a role today (Panel, product detail page and the products behind a figure), they MUST stay hidden, including through sorting, filters, chart data or shared links. Screens that show costs to a role today, such as Costes for viewers, keep that access; changing it is a separate decision.
- **FR-031**: All text MUST be Spanish (es-ES) from the shared text catalogue, with euro amounts, dates and numbers in Spanish format.
- **FR-032**: Every screen MUST meet WCAG 2.2 level AA in both appearances and remain usable at 1280, 768 and 375 px and at 200% zoom.
- **FR-033**: The app MUST NOT load typefaces, icons, images or scripts from third parties, and MUST stay within its existing download-size limits unless a change is justified in the plan.
- **FR-034**: The feature MUST NOT add an always-on service or a new data platform, and MUST stay within the shared monthly budget.
- **FR-035**: Any change to an interface between services MUST be made contract first and be backward compatible, or versioned.
- **FR-036**: Tests, demonstrations and screenshots MUST use synthetic data only; Stitch sample content MUST NOT be copied into the repository.

### Key Entities *(include if feature involves data)*

- **Pattern reference**: The link between an app screen and the Stitch patterns it uses, with the elements adopted and those left out; used for the visual review.
- **Tab**: A section of a screen, with its Spanish name, address, permitted roles and order.
- **Table view**: The search, filters, order and page a user is looking at; it can be shared by link and holds no personal data.
- **Display preference**: Visible columns, density, rows per page, collapsed navigation and appearance, kept in the browser only, with no business or personal data.
- **Chart period**: The interval shown, how its points are grouped, and the filters that apply.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of screens pass the visual review against the Stitch patterns, in light and dark appearance, and the owner accepts Panel, Propuestas, the product detail page, Configuración and Administración.
- **SC-002**: Any Configuración or Administración task is reached in at most two actions from any screen, and 100% of tabs open correctly from their own link for each permitted role.
- **SC-003**: At least 80% of the team members who try three reference tasks (find a product at risk, change a setting, review a proposal line) rate the new interface clearer than the current one, and none finds a task harder.
- **SC-004**: With a synthetic dataset of 10,000 products, 50,000 audit entries and three years of daily history, the first rows of any list appear within 2 seconds, and a search, filter, sort or page change shows its result within 1 second in 95% of attempts.
- **SC-005**: With the same dataset, every chart is readable within 2 seconds and responds to a period selection within 1 second.
- **SC-006**: In 100% of tested combinations of search, filter and sort, results and totals match an independent calculation over the complete dataset.
- **SC-007**: 0 lists are cut without saying so, and 0 cost figures or personal data appear where the rules forbid them.
- **SC-008**: 0 serious or critical accessibility violations on 100% of screens and tabs, and every story can be completed with the keyboard alone.
- **SC-010**: At 1280 px, collapsing the navigation panel gives the content at least 160 px more width, takes effect within 0.3 seconds, and loses no filters, scroll position or entries in 100% of screens.
- **SC-009**: 100% of existing automated journeys pass with unchanged business behaviour, and the added monthly running cost is EUR 0 in fixed services.

## Assumptions

- "Stich" means the owner's Google Stitch project named above, as it was on 2026-12-25. Later changes in Stitch are not picked up automatically.
- "Modern big data" means that tables and charts stay fast and useful with large volumes. It does not mean adopting a big-data platform: the size of the business and the EUR 120 monthly budget do not justify one.
- The volumes in SC-004 are test sizes chosen with room for growth. They are not the real figures of the business.
- "Tabs in configuration" covers Configuración and also Administración, which has the same problem. Proveedores, Importaciones and Carga local remain separate destinations in the navigation, and the erasure of a customer's data stays in Pedidos.
- The current navigation groups and Spanish names stay; Stitch changes their look, not their structure.
- Some lists need search and sorting work in the services that own the data. This is part of the feature, limited to reading data the user can already see.
- The visual direction in the design document of feature 003 remains valid where it matches the Stitch screens; the plan records the differences.
- The interaction rules in "Navigation panel" and "Clarity and feedback" were reviewed against the ui-ux-pro-max guidance. Its suggested colours, typefaces and tools were not used, because the brand and the Stitch reference decide the look.
- The navigation panel is resized only by its button; dragging its edge and choosing its width are not included.
- Delivery can be gradual, screen by screen, in the order of the stories.
- No logo version for dark backgrounds exists, so the light plate behind the logo stays in dark appearance, as the dark Stitch screens also show.

### Dependencies

- Read access to the Stitch project during design and review.
- The existing shared components, text catalogue, charts, product detail page and permissions from features 003, 012, 014 and 021.
- A large synthetic dataset, produced with the project's own test-data tools.

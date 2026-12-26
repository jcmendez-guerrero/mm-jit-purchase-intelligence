# UI contract: patterns and behaviour

Reference: the Stitch project "MIGRATED COPY of Mundo Mascotix Design System". Precedence and exclusions are in the [spec](../spec.md#design-reference).

## 1 Look

| Element | Light | Dark |
|---|---|---|
| Page background | current token | `#00171D` |
| Panel | white | `#002028` |
| Raised panel, table header | current token | `#042630` |
| Accent | brand primary | `#4CC3E6` |
| Logo | on its plate | on the light plate |

Rules: every colour is a token; text contrast is at least 4.5:1 and marks and control borders 3:1 in both appearances, checked by `theme-contrast.test.ts`. A value that fails is adjusted, because accessibility comes first.

## 2 Screen composition

| Screen | Order of blocks |
|---|---|
| Panel | header with period and data age; figure cards; demand and forecast (wide) beside ABC/XYZ (narrow); replenishment alerts (wide) beside weekly budget (narrow); remaining charts and accuracy |
| Propuestas | header with week and status; supplier tabs with line counts; condition cards; lines; footer with the total, always visible |
| Product page | heading; figure cards; demand and forecast (wide) beside stock diagnosis (narrow); lots by expiry date |
| Calidad | header; figure cards; review lists |
| Administración | header; tabs; figure cards in Estado |

Every other screen: header, then its content in panels. A block without data in the system is left out. Below 1024 px, wide and narrow blocks stack in the order above. At most one primary action per screen.

A figure card holds a label, an icon, the figure, a short note and, only where a real limit exists, a progress bar.

## 3 Navigation panel

- Toggle: a button at the foot of the panel, same place in both states, `aria-expanded`, `aria-controls`, name "Contraer menú" or "Expandir menú".
- Collapsed: 4.5rem wide; isotype; a line between groups; targets of 44 by 44 px; the accessible name stays; a label appears on pointing and on focus and closes with Escape.
- Current destination: colour, a bar on the leading edge and `aria-current="page"`, also on pages below it.
- Below 1024 px: the existing drawer, with full names; the saved state is neither used nor changed.
- No two destinations share an icon.

## 4 Tabs

- `role="tablist"`, `tab`, `tabpanel`; arrows, Home and End move focus; Enter or Space opens.
- The row scrolls sideways inside itself when it does not fit, and the focused tab is brought into view.
- Every row of tabs uses this component: Configuración, Administración and the suppliers of a proposal.
- An unknown tab or one without permission shows a message and a link to the first permitted tab.

## 5 Table

- Toolbar: search, filters, count, columns, density. The count reads "120 de 10.000" when a search or filter applies.
- Header stays visible; the identifying column stays visible and cannot be hidden; numbers are right-aligned with equal-width digits.
- Pages: first, previous, numbers, next, last, and rows per page.
- Search waits 300 ms after the last key; only the answer to the last request is shown.
- While updating, the previous rows stay, marked `aria-busy`, and the count is announced when it ends.
- No match: name the active filters and offer to remove them. Empty list, error and expired session keep their existing states.
- Status pills stay on one line; shortened text is available on pointing, touch and focus.
- Focus is never hidden by the fixed header or footer (scroll padding).

## 6 Charts

- Title, text summary, legend beside the chart that shows and hides series, table alternative, existing drill-down and export.
- Real demand is a solid line; forecast is dashed; the band has its own pattern or opacity and name.
- A vertical line labelled "Hoy" separates past and forecast.
- Granularity: Automático, Días, Semanas, Meses. The current grouping is written in words, for example "Media diaria por semana, con mínimo y máximo".
- Period: two range inputs named "Inicio del periodo" and "Fin del periodo", whose value is read as a date, and "Ver todo".
- The chart takes keyboard focus; left and right move between points and announce date and value.
- The table shows the exact daily values of the visible period.
- ABC/XYZ: a table with rows A to C and columns X to Z; each cell prints the number of products, the value for roles with cost access, and is a button that opens its products.

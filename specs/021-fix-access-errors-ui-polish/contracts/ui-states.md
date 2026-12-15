# UI contract: screen and panel states (FR-009 – FR-017)

## Screen-level load (every screen under `apps/web/src/features/*`)

Exactly one of:

| State | Renders | Never renders |
|-------|---------|---------------|
| loading | `ScreenState loading` | tabs, forms, error |
| refused (`auth_forbidden_role`) | `NoAccess` only (message + "Ir al panel de control") | tabs, forms, placeholders, retry |
| error (any other code) | `ScreenState error` with one "Reintentar" | tabs, forms, placeholders |
| loaded | content (tabs, sections, tables) | screen-level placeholder |

A section inside a loaded screen may have its own error, shown inside that section with the same three-part order.

## Panel and card error order

Title → message → "Reintentar". Retry uses `Button variant="secondary" small` everywhere.

## Indicator card slots (in this order, aligned across a row)

1. label (and help icon)
2. value or state text
3. notes: basis, period, refresh time and source
4. parts list (when present)
5. "Cómo se calcula" disclosure
6. actions row, pinned to the bottom: "Reintentar" (error) or "Ver detalle" (drill-down)

## Layout rules

- Vertical gap between stacked blocks inside a card or a page: `--mmi-space-4`; between page sections: `--mmi-space-5`.
- Card and message-box padding: `--mmi-space-5`.
- Tabs in one group: equal width and height; a label wraps to at most two lines.
- Buttons of one kind and size share height, padding and font size.
- Disclosure summaries and help icons: pointer cursor, visible focus ring, operable with Enter/Space.
- Valid in light and dark themes, at 1280 px and 768 px widths.

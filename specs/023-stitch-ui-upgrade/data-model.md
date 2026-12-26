# Data Model: Stitch Look, Tabbed Settings and Large-Data Tables and Charts

No table, column or migration is added. The feature defines exchanged shapes, browser state and configuration in code.

## Page query (web to gateway to service)

| Field | Type | Rules |
|---|---|---|
| `q` | text, 2 to 60 characters | optional; trimmed; matches part of SKU or name, ignoring case and accents |
| filters | per list | allow-listed in the [list register](contracts/list-register.md) |
| `sort` | text | allow-listed per list and role; otherwise `request_invalid` |
| `order` | `asc`, `desc` | only with `sort` |
| `page` | integer from 1 | a page past the end returns the last page |
| `page_size` | 25, 50, 100, 200 | default 50 |
| `version` | text | optional; sent when only the page changes |

## Page information (`page_info.v1`)

| Field | Type | Meaning |
|---|---|---|
| `total` | integer | records that match the search and filters |
| `total_all` | integer | records in the list for this user, before search and filters |
| `page`, `page_size` | integer | what was returned, after clamping |
| `sort`, `order` | text or null | the order applied |
| `version` | text | hash of the ordered keys of all matching records |
| `changed` | boolean | the list differs from the `version` sent |

Rules: `total <= total_all`; the keys behind `version` are never returned; no field is derived from an amount hidden from the role.

## Ordering

1. records with a value, in the requested direction;
2. records without a value ("Sin dato");
3. records with unlimited stock ("Ilimitado"), when sorting by stock or coverage.

Groups 2 and 3 stay last in both directions. Ties: SKU ascending, then the internal key.

## Table view (browser, page address)

| Parameter | Content |
|---|---|
| `buscar` | search text; absent in Pedidos |
| `orden`, `sentido` | sort column id, `asc` or `desc` |
| `pagina` | page number, omitted when 1 |
| one per filter | Spanish names from the list register |

With several tables on a screen, each parameter carries the table id as prefix (`errores.pagina`); the list register names the ones without. Unknown values are ignored and named in a notice.

## Display preferences (browser local storage)

| Key | Values | Default |
|---|---|---|
| `mmi.ui.appearance` | existing | `system` |
| `mmi.ui.density` | existing | `comfortable` |
| `mmi.ui.nav` | `expanded`, `collapsed` | `expanded` |
| `mmi.ui.table.<id>` | `{ "hidden": [column ids], "size": 25, 50, 100 or 200 }` | none hidden, 50 |

A damaged or unknown value gives the default without an error. The identifying column is never accepted in `hidden`. No search text, filter, SKU or personal data is stored.

## Tab

| Field | Rule |
|---|---|
| `id` | the last part of the address, Spanish, stable |
| `labelKey` | text from the catalogue |
| `roles` | the roles that may see it; the server still decides |
| `order` | position in the row |

| Screen | Tabs in order |
|---|---|
| Configuración | `compras`, `stock-seguridad`, `demanda`, `prevision`, `auditoria` (admin) |
| Administración (admin) | `estado`, `alertas`, `usuarios`, `registro` |

States of a tab's content: loading, ready, updating, error with retry, not permitted, unknown.

## Chart point and group

| Field | Meaning |
|---|---|
| `from`, `to` | first and last day of the group |
| `value` | day: the value; group of demand: mean of the days with data; group of stock value: last value |
| `low`, `high` | lowest and highest day in the group |
| `days_with_data` | how many days the mean covers |
| `stockout_days` | days in the group with a stockout |
| `forecast`, `upper` | daily forecast mean and the highest upper bound in the group |

A day without data is a gap, never zero. The lowest `low` and highest `high` of all groups equal the lowest and highest day of the period. Stock values stay decimal text; numbers are used only to position the marks.

## Chart period (browser, in memory)

`from`, `to`, `granularity` (`auto`, `day`, `week`, `month`) and the hidden series. It narrows data already loaded; changing the screen filters resets it.

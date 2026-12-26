# List register

Every table in the app. "Service" lists search, filter, sort and page over the complete list in the service that owns it. "Browser" lists cannot exceed 200 records in normal use; if one does, it moves to "Service". Costs marked `€` are sort keys only where the role sees that amount today.

## Service

| Id | Screen, list | Owner | Sort keys | Filters |
|---|---|---|---|---|
| `alertas` | Panel, replenishment alerts | inventory | sku, name, severity, available, expiry | `tipo`, `gravedad`, and the Panel filters |
| `detalle` | Panel, products behind a figure | inventory | sku, name, figure (`€` for money figures) | those of the figure |
| `errores` | Calidad, records to review | inventory | sku, reason, quantity, created | `motivo` |
| `incidencias` | Calidad, sync problems | inventory | sku, kind, code, first seen, last seen | `tipo` |
| `cartera` | Calidad, products of a portfolio group | inventory | sku | those of the group |
| `costes` | Costes | procurement | sku, name, supplier, cost `€`, status, verified | `proveedor`, `estado` |
| `cambios` | Costes, updates to the ERP | procurement | sku, supplier, value `€`, status, created | `estado` |
| `proveedores` | Proveedores | procurement | name, status, classification | `estado`, `clasificacion` |
| `productos` | Proveedores, products of a supplier | procurement | sku, name, cost `€`, verified | `origen` |
| `revision` | Proveedores, records to review | procurement | kind, created | `tipo` |
| `lineas` | Propuestas, lines | procurement | sku, name, quantity, unit cost `€`, total `€`, risk | `proveedor`, `riesgo`, `modificada` |
| `escenario` | Escenarios, lines | procurement | sku, name, quantity, unit cost `€`, total `€` | `proveedor` |
| `pedidos` | Pedidos | procurement | registered, needed, state | `estado`; search text in memory only |
| `cuarentena` | Importaciones, quarantine | forecast | row, reason | `motivo` |
| `registro` | Administración, access audit | gateway | time | `persona`, `accion`, `resultado`, `desde`, `hasta` |
| `auditoria` | Configuración, rule audit | gateway, from three services | time | `ambito`, `resultado`, `desde`, `hasta` |
| `carga` | Carga local, records to review | local loader | reason | `motivo` |
| `carga-diferencias` | Carga local, differences still open | local loader | sku, reason | `motivo` |

`persona` holds a staff user id, as the audit filter does today. It is personal data, so it is kept in memory and not in the address.

The parameters of the Panel alerts, of the products behind a figure and of a screen's only list carry no prefix; every other list has its id as prefix.

What a list belongs to is also in the address: `propuesta`, `escenario`, `proveedor` (Proveedores), `cartera-grupo` with its filters `cartera-categoria`, `cartera-proveedor` and `cartera-origen`, and `conjunto` (Importaciones).

### Suppliers in selectors

Proveedores, Costes and Escenarios still load the full supplier list once. The selectors, the bulk assignment, the scenario terms and the targets of a merge need every supplier with its terms, not one page of them. Limit: this holds for some hundreds of suppliers. With thousands, give the service a read with id and name only and a search in the selector.

## Browser

The ids are the ones the app keeps the columns, density and rows per page under.

| Screen | Lists |
|---|---|
| Panel | `precision` accuracy by group, `grafico` table of a chart (at most 1,096 rows, already loaded for the chart) |
| Product page | `lotes` lots, `prevision` forecast and `demanda` daily sales of one product |
| Calidad | `cartera-peores` worst products of the portfolio (fixed short list), `anomalias` unusual days of one product |
| Propuestas | `proveedores-propuesta` suppliers of one proposal, `alternativas` suppliers compared for one line |
| Escenarios | `escenarios`, `comparacion` |
| Costes, Pedidos | `lotes` lots behind a cost, `lineas-pedido` lines of one order |
| Proveedores | `condiciones-historial` conditions, `valores-efectivos` effective values |
| Importaciones | `importaciones` imports, `conjuntos` datasets, `importacion-muestra` sample rows, `importacion-columnas` column mapping |
| Configuración | `reglas` policies, `reglas-vista-previa` products a policy change affects, `reglas-historial` their versions |
| Administración | `admin-frescura`, `admin-sincronizacion`, `admin-estimaciones`, `admin-ejecuciones` (all of them, not the first 20), `admin-escrituras`, `admin-cola`, `admin-alertas`, `admin-usuarios` |

## Previews in the browser

Bulk assignment (`asignar` and its result lists), supplier import (`proveedores-importar`) and column mapping show the answer to something the user has just sent. The complete count is stated and every row can be reached; messages that name only the first 10 SKUs link to the full table.

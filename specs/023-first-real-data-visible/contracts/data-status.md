# Contract: data availability

**Schema**: `packages/contracts/dto/data_status.v1.schema.json` (new). No additional properties.

| Property | Type | Required |
| --- | --- | --- |
| `state` | `never`, `loading`, `failing` or `complete` | yes |
| `as_of` | date-time or null | yes |

**Service route**: `GET /status/data` on inventory-service. Any authenticated role. Rules in `../data-model.md`.

**Gateway route**: `GET /api/data-status`. Any office role (`viewer`, `buyer`, `approver`, `admin`); a user with only `shop` has no screen with ERP data and is refused (feature 022). Forwards the answer unchanged. If inventory-service does not answer, it returns the usual unavailable error and the web shows no banner: the screens report that error themselves.

**Matrix**: register the schema, the service route (`service_endpoint`, owner inventory-service, consumer api-bff) and the gateway route.

## Screen behaviour

| State | Banner (Spanish text in `es-ES.json`) | Tone |
| --- | --- | --- |
| `never` | Todavía no se han recibido datos de Siweb: ninguna recogida ha informado de su resultado. | warning |
| `loading` | Los datos de Siweb aún están llegando: las cifras son parciales. | notice |
| `failing`, with `as_of` | La recogida de datos de Siweb ha fallado o está bloqueada. Datos del {{fecha}}. | warning |
| `failing`, without `as_of` | La recogida de datos de Siweb ha fallado o está bloqueada. Todavía no hay datos. | warning |
| `complete` | no banner | |

Users with the role `admin` also see the link «Ver estado de la recogida». Others do not. The banner appears only on routes marked as dependent on ERP data.

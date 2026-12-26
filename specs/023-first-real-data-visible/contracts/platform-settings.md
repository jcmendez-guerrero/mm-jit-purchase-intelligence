# Contract: settings and operator commands

## Container settings

| Setting | Given to | Meaning |
| --- | --- | --- |
| `AZURE_CLIENT_ID` | every app and job | client id of the workload's own identity; added by the Bicep modules |
| `MMI_ENTRA_AUDIENCE` | inventory-service, forecast-service | client id of the service's API registration; audience accepted in Entra tokens. When absent, the present audience is used (local development) |

## Deployment parameters

`inventoryApiClientId` and `forecastApiClientId` (Bicep), from the GitHub secrets `INVENTORY_API_CLIENT_ID` and `FORECAST_API_CLIENT_ID`. Never committed.

## `python -m mmi_common.preflight [own-queue]`

Exit 0 when every check passes, 1 otherwise. All checks run, so one execution names every broken dependency. The migration job of every service runs it except the gateway, which uses neither the queue nor service tokens. Output is defined in `../data-model.md`. Outside the deployed environment (`MMI_ENV=dev`) it exits 0 without checking.

## `scripts/setup-service-identities.sh`

`<resource-group> <identity-prefix>`. Run by the owner. Creates what is missing, changes nothing that already matches, and prints the two client ids to be stored as GitHub secrets. Creates no password.

## `scripts/start-connector-job.sh`

`<resource-group> <job-name> check | accept <kind> | sync`

- exit 2: wrong usage; exit 3: an execution is already running, nothing started
- `sync` ignores the night window but not the hourly allowance or the pending check

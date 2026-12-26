# Data model: First real data visible in the deployed system

No table is added. One stored row is removed once.

## Existing data used

- `inventory.sync_status` (feature 022): one row per kind of data, replaced by each status event. Fields used: `state`, `last_run_at`, `last_success_at`, `first_load_done`.
- `inventory.products`: only to know whether any product exists.
- `integration.sync_checkpoints`: the `movements` row is deleted once by a migration (research R8).

## Data availability state (calculated, not stored)

Rules are applied in order; the first that matches wins. `now` is UTC.

| Order | Condition | State |
| --- | --- | --- |
| 1 | No status rows, and products exist (local data loaded from files) | `complete` |
| 2 | No status rows | `never` |
| 3 | The newest `last_run_at` is more than 30 hours old, or any kind is `failed` or `blocked` | `failing` |
| 4 | Any kind has `first_load_done` false | `loading` |
| 5 | Otherwise | `complete` |

| Field | Meaning |
| --- | --- |
| `state` | one of the four values above |
| `as_of` | oldest `last_success_at` among the kinds that have one; null when none has |

Failure is tested before `loading`, so a collection that reports but has never succeeded is `failing` with a null `as_of`, never `never`. An attempt that cannot report leaves no row (research R7): until the first report the state is `never`, and its text says that no collection has reported.

`as_of` uses the oldest value so that the screen never claims to be fresher than its weakest source.

## Preflight result (log line only)

`dependency` is one of `queue`, `blob`, `erp_secret`, `inventory-service`, `forecast-service`. `type` is the exception class name or `missing_role`. No address, identifier or exception text.

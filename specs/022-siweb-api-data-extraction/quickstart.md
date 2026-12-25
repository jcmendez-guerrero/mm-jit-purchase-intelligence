# Quickstart: validating real ERP data for forecasts

Synthetic data only in steps 1 to 5. In a worktree, first run:

```bash
export PYTHONPATH=$PWD/packages/testing/src:$PWD/packages/contracts/python
```

## 1. Tests per package

Run `python -m pytest` in `packages/testing`, `packages/contracts`, `services/siweb-connector`, `services/inventory-service`, `services/procurement-service` and `services/forecast-service`; run `npm test` in `apps/web`. Expected: all pass, with a test for each of the six differences in the [spec context](spec.md) that fails on the code before this feature.

## 2. Contracts and gates

```bash
cd scripts && python -m gates run --report gate-report.json
```

Expected: no gate fails. `not_run` is acceptable only for the gates the integration README lists.

## 3. End to end on files

```bash
python -m pytest infra/tests/test_pipeline_e2e.py infra/tests/test_local_load_e2e.py
```

Expected: stock per warehouse and lot equals the mock's source; no unlimited item or service appears in risks or proposals; eligible products have a forecast.

## 4. End to end on blob storage

The same journey against Azurite, with **no shared folder** between services. Expected: no poison message, and forecasts and supplier costs present. This is the test that would have caught [R7](research.md).

## 5. First load, limits and mismatch

| Scenario | Expected |
| --- | --- |
| Allowance of 50 requests, several runs | Resumes without gaps or duplicates; never more than the allowance in any 60 minutes, including a retried run |
| Field removed from every row (20 or more) | That kind fails with `contract_drift`, its stored data is unchanged, the other kinds complete |
| Field removed from one row | That row is in the issue list, the rest is stored |
| A single new movement, defective | It is in review, movements end `partial` with `few_rows`, and the next night reads it again |
| Supplier removed from one product | Link marked as removed, one review item, costs kept |
| Eight simulated nights | No kind exceeds the ages of SC-006 |
| No passing check, host that is not the mock | Kind is `blocked` and no request is sent |
| 100,000 synthetic movements in one payload | The inventory worker finishes in under 10 minutes and 1 GiB (open point O5) |

## 6. Deployed environment (owner, after approval)

1. Deploy with the usual workflow. It needs its manual approval.
2. Put the reader token in Key Vault under the configured name ([token runbook](../../docs/runbooks/token-rotation.md)).
3. Start the connector job by hand with `python -m job check`. Expected: `CHECK_OK` for the six kinds. If one is `not_verifiable` because the ERP has no example, decide whether to accept it (`--accept <kind>`). Record the outcome in the internal wiki (T129), not here.
4. Compare the reported product and variant totals with the [capacity formula](research.md#r8-request-budget-and-schedule).
5. Let the night schedule run. The next morning, open Estado: every kind shows progress or completion.
6. Confirm that the forecast and procurement workers finish without `POISON_MESSAGE` or an authorisation error (open point O6).

## Outcome of steps 1 to 5 (T083, 2026-12-22, local worktree, synthetic data only)

| Step | Outcome |
| --- | --- |
| 1. Tests per package | Pass: siweb-connector 243, inventory-service 538, procurement-service 1,006, forecast-service 324, api-bff 451, siweb-cost-writer 65, `packages/testing` 246, `packages/contracts` 404, `infra/tests` 77 (live tests skipped there and run in steps 3 and 4), web 927 (Node 22, as in CI). Figures after phase 10 (T100 to T108, 2026-12-23). The connector, inventory and procurement suites and `infra/tests/test_migrations_postgres.py` (13) also pass on a local PostgreSQL 18. Fixtures that used `stock_total` now use `total_on_hand`; no assertion was weakened. |
| 2. Contracts and gates | contracts, isolation, integration, security and cost pass. The security gate first failed only because the gate ran without the worktree on `PYTHONPATH` and imported the main checkout; with it, 8 of 8 commands pass. e2e: the Playwright run found one failure, a Quality-screen test that did not answer the new `/api/data-quality/sync-issues` request; fixed by adding that answer (328 passed, 52 skipped after phase 9). Prettier is not applied repository-wide (223 files differ, most untouched here) and markdownlint has no repository config; both are left as they are. |
| 3. End to end on files | `test_pipeline_e2e.py` passes (2 tests): six kinds collected, stock, segments and lots in inventory, a completed forecast, supplier costs in procurement, a proposal solved. It failed once only when run at the same time as the gates, which start their own stack. `test_local_load_e2e.py` live run not done here: its loader reaches the stack through ports published to the host, which the local Docker (Colima) refuses; its static checks pass. |
| 4. End to end on blob storage | Pass (`infra/tests/test_blob_pipeline_e2e.py`): six kinds collected through Azurite with no shared folder, forecasts and supplier costs present, no poison message. Its first runs failed because the connector wrote to a container named `raw` instead of `raw-payloads`; fixed. |
| 5. First load, limits and mismatch | Covered by tests, all passing: allowance and resume (`test_bucket.py`, `test_backfill.py`, `test_freshness.py` with an allowance of 150 over 8 nights); drift and single bad rows (`test_shapes.py`, `test_failure_modes.py`); answers without their list, rows without an identifier and errors in the middle of a run (`test_defective_answers.py`); one defective new movement (`test_failure_modes.py`); supplier removed (`procurement-service/tests/test_consumer.py`); no passing check (`test_failure_modes.py`, `test_contract_check.py`). 100,000 movements: 1.6 s and 158 MiB on SQLite (research O5); not measured on PostgreSQL, for the same port reason as step 3. |

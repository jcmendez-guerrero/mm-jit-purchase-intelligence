# Quickstart: validate that real data reaches the screens

## A. Without Azure (developers, CI)

```bash
export PYTHONPATH=$PWD/packages/testing/src:$PWD/packages/contracts/python
python -m pytest packages/contracts/tests infra/tests/test_workload_identity_wiring.py infra/tests/test_alert_rules.py
(cd services/inventory-service && python -m pytest tests -k "data_status or indicators")
(cd apps/web && npm test -- DataStatusBanner)
(cd scripts && python -m gates run)
az bicep build --file infra/bicep/main.bicep --stdout > /dev/null
```

Expected: all pass. Removing `AZURE_CLIENT_ID` from either module makes the wiring test fail (FR-013).

## B. Deployed environment (owner)

Each step needs the previous one. Record results in the internal wiki.

1. Run `scripts/setup-service-identities.sh` and store the two client ids as GitHub secrets.
2. Set the repository variable `DEPLOY_ALERTS` to `true`.
3. Run the `deploy` workflow with *what-if only* and review it, then run it for real. Expected: each migration job logs `PREFLIGHT_OK`; a broken dependency makes the workflow fail.
4. Sign in as administrator. Expected: the dashboard opens without errors and the banner says that no data has been received.
   Until step 5 is done, expect one failed-collection message a day with the reason `check_required`; it confirms that the collection alert works.
5. Complete Gate 0 (feature 001, T129), then run `scripts/start-connector-job.sh … check`. Expected: `CHECK_OK` for each kind, or the steps of `docs/runbooks/first-erp-connection.md`.
6. Run `scripts/start-connector-job.sh … sync`, or wait for the night. Expected: `SYNC_OK` for warehouses, products and variants; within about 20 minutes products appear and the banner changes to "partial".
7. Follow the first load for 7 nights (SC-002, SC-003). When it ends the banner disappears.
8. Alert test, agreed with the owner, once the first load has ended: remove the setting `MMI_QUEUE_URL` from the forecast worker job only. It then fails every 10 minutes before reading anything, so waiting messages stay in the queue. Confirm that one message arrives in under 2 hours, not several (SC-006). Run the `deploy` workflow again to restore the setting, and check that the next run succeeds.

# Research: Real ERP data for forecasts

**Date**: 2026-12-20. Sources: the ERP interface description 1.3.0 supplied by the owner (not committed), and the code on this branch. Nothing here was checked against the live ERP or the deployed environment.

## R1. Stock per warehouse, lot and expiry, and tax rates

- **Decision**: Replace the per-variant call to `/variants/{id}/lots` with `GET /inventory/variants/{id}`. Its `stock_levels` carry warehouse, batch, expiry, on hand, reserved and available; the same answer carries `price_tax_rate` and `cost_tax_rate`. The sync kind keeps the name `lots`, so checkpoints, pipeline triggers and consumers stay as they are.
- **Rationale**: One request per variant serves FR-002 and FR-012, and the path is already on the reader allowlist. `_lot_row` already understands `on_hand`.
- **Alternatives considered**: `/variants/{id}/stock` (has the levels but no tax rates, so it would double the requests); keeping `/lots` (no quantity: today every lot is deleted); rebuilding lots from movements (drifts from the ERP).

## R2. Unlimited stock

- **Decision**: Add `variants.is_infinite_stock`. No stock snapshot is written for such a variant, and it is left out of the stock export, risks, coverage and stockout figures, the same way services are.
- **Rationale**: Without a snapshot, history reconstruction has no starting point and marks no stockout days. The explicit flag also hides snapshots taken before a product became unlimited.
- **Alternatives considered**: a very large number (distorts stock value and coverage); a nullable quantity (every reader of the snapshot would need a new case).

## R3. Missing figures are not zero

- **Decision**: When a variant that is not unlimited arrives without `total_on_hand`, write no snapshot and open an issue. `GET /export/stock` uses each variant's own latest snapshot instead of the latest date for all, and leaves out a variant that has never had one.
- **Rationale**: The export today returns 0 when a variant has no snapshot on the latest date, which would cause a false purchase.
- **Alternatives considered**: copying yesterday's row forward (invents an observation and hides its age).

## R4. Services, unit and pack size

- **Decision**: Store `products.product_type` and `products.unit_of_measure`. `variants.is_service` is derived from the product type in both the product and the variant step, so the order of arrival does not matter. `pack_size` is written only when a value is present.
- **Rationale**: Every reader already uses `variants.is_service`, so only its source changes.

## R5. Source-document identifiers

- **Decision**: Change `stock_movements.reference_id` from a number to text of 60 characters, in the model, the migration and both mappers.
- **Rationale**: The only reader is the receipts export, which prefers `reference_number`. No query filters or sorts by this column.
- **Downgrade**: values that are not numbers become empty; the migration says so.

## R6. Tax rates and supplier details in procurement

- **Inventory**: `products.vat_rate` in inventory has never had a buyer input; the buyer's rate lives only in procurement. The column therefore holds the ERP rate only: set when all variants agree, unchanged when the ERP sends none or the variants disagree, and its comment says so. The buyer's-value rule is applied in procurement alone, and the inventory indicator for a missing rate keeps its meaning (no ERP rate).
- **Decision**: The `lots` payload gains a `variant_details` list (variant, product, SKU, name, both tax rates). Procurement, which already receives this event and ignores it, upserts `product_refs` from it. The selling tax rate fills `vat_rate` when `vat_source` is not `buyer`. A difference from a buyer rate, or between variants of one product, opens a review item; with conflicting ERP rates the product-level lookup returns no rate. `erp_supplier_links` gains `supplier_reference` and `is_preferred`.
- **Removed links**: the `supplier_costs` payload lists the products read, so a supplier missing from a successful answer is marked as removed and sent to review. Its costs stay; a person decides.
- **Rationale**: The recargo table is keyed by the product's VAT rate. Using the existing event avoids a new service call. It also fills `product_refs` before the first proposal, which today is the only thing that fills it. The purchase tax rate is kept in inventory (`variants.erp_cost_vat_rate`) for reference: costs are computed with the selling rate, which is the key of the recargo table.
- **Order**: details are collected before supplier costs, so the net cost is usually known on first import. A cost stored without a rate gets a new version once the rate is known.
- **Alternatives considered**: sending the rate through the stock export (arrives only when a proposal is generated).

## R7. Data does not flow between services in Azure

- **Finding**: The connector writes payloads to Blob Storage, but the inventory, forecast and procurement workers read and write only local files (`LocalBlobReader`, `FileBlobs`, `LocalBlobWriter`, `FileWriter`). `AzureBlobReader` exists and no worker uses it. A blob address read as a file raises `OSError`, which the dispatcher treats as a poison message. Events from inventory to forecast and from forecast to procurement point to a file in another container. Compose hides this because all services share one volume.
- **Decision**: One shared `mmi_common.blobs` with a reader and a writer chosen from the environment: `MMI_BLOB_ROOT` (files) or `MMI_BLOB_ACCOUNT_URL` (managed identity). Outside `dev`, having neither is a start-up error. All workers and apps that publish or consume events use it. Service events go to a new private container `event-payloads`; the raw container keeps a single writer.
- **Failure rule**: a missing blob is poison; a network, permission or throttling error is raised so the message is retried.
- **Message age**: today a message older than 24 hours goes to poison, and the queue deletes any message after 7 days without notice (the storage default, because none is set). A worker stopped for a day would lose data. Decision:
  1. Data events (`siweb.sync.completed`, `siweb.sync.status`, `inventory.snapshot.created`, `inventory.demand.updated`, `forecast.completed`) are accepted for 6 days. Their payloads last 30 days, and an older event of the same kind is already ignored by state, so a late one does no harm. Commands keep their limits: 1 hour for cost writes and 24 hours for the rest.
  2. Every message, including those moved to poison, is sent without expiry, so only the age check decides and its result is visible.
  3. A data event older than 6 days goes to poison and the existing alert fires. Recovery is collecting again, not replaying: lists and stock repeat every night, details within 7 days, and demand and forecasts are recalculated with the next data. Only movements need action: the runbook moves the movement position back to the date of the oldest event set aside. Movements read twice count as already known.
  - **Alternatives considered**: replaying the poisoned message (the age check rejects it again, and a fresh date could let old stock overwrite newer stock); no age limit (an old lots payload could replace newer lots).
- **Names**: the demand and snapshot payloads use one name per day, so a second run on the same day overwrites content an unread message refers to and fails its checksum. Names get a content hash.
- **Cost**: one container in the existing account, payloads of about 100 bytes, deleted after 30 days.
- **Alternatives considered**: putting payloads inside messages (queue messages are limited to 64 KiB, and it changes every event contract); one container per producer (more role assignments; the checksum in the message already detects tampering).

## R8. Request budget and schedule

- **Finding**: The connector runs once per night and stops when its 500 tokens are spent, so a night gives little more than 500 requests. The bucket also starts full and refills, so a run can exceed 500 in its first hour, and a retried job starts with a full bucket again.
- **Decision**:
  1. Run hourly, `0 23,0-4 * * *` UTC. The existing Madrid night-window check (01:00–06:00) makes the runs outside it exit at once in either season, leaving five useful runs.
  2. Replace the refill rule with a sliding 60-minute allowance stored in the unused table `rate_budget_log`, one row per minute. Retries and manual runs share it.
  3. A run may wait up to 15 minutes for allowance, then saves its position and exits.
  4. A kind already committed in the current night window is skipped, so later runs spend their allowance on unfinished work.
  5. Per-item kinds read their list once per cycle and keep the identifiers in the checkpoint. Today every run lists the whole catalogue again.
  6. The share of 500 covers reads and writes. The cost writer is switched off and has no hourly limit of its own. Before it is switched on, it must enforce 50 requests per hour, and the connector goes down to 450 (`MMI_SIWEB_REQUESTS_PER_HOUR`). Two fixed limits need no table shared between services.
- **Capacity**: up to 5 × 500 = 2,500 requests per night, 17,500 per week. SC-006 holds while `variants + products + variant list pages + product list pages + 7 × nightly pages` stays below that. The nightly pages are those of warehouses, products, variants and new movements; the two separate lists are read once per cycle by stock detail and supplier costs. The check command reports both totals, so the owner can confirm it before the first load.
- **Turns**: stock detail and supplier lists each need several nights in a large catalogue. They take turns, one complete cycle each: a new `lots` cycle waits while a supplier cycle is unfinished or due. Otherwise `lots` would start again every night and use the allowance first. A supplier cycle that fails does not hold `lots` back.
- **Cost**: at most about 100 minutes per night on 0.5 vCPU, inside the existing job caps. `test_cost_guardrails.py` must still pass.
- **Alternatives considered**: one long paced run (pays for hours of waiting, and the job limit is one hour); a higher share (needs the other application's agreement, V6).

## R9. Detecting a mismatch with the documentation

- **Decision**: One table of expected fields per kind in the connector (`contract/shapes.py`), used by both the check command and every collection.
  - **Block**: rows are judged in blocks of at least 20. A page with 20 rows or more is one block; shorter pages and single details are joined, within the run, until they reach 20. Nothing of a block is stored before it is judged. The kind stops asking at the first changed block, so the others keep their allowance.
  - **Drift** (stop the kind): a required field is absent, or has the wrong type, in every row of a block.
  - **Bad record** (review list): the problem affects only some rows, or the last block has fewer than 20.
  - **Complete lists** (warehouses, products, variants): a list with no usable row at all is drift whatever its size. There is nothing to store, and announcing it could mark products as discontinued.
  - **Movements**: if a run reads fewer than 20 rows and none is usable, they go to review, the position does not advance and the kind ends `partial` with `few_rows`. The next night reads them again with newer ones, which gives a good row or enough rows to call it drift. No movement is skipped.
- **Rationale**: A renamed field affects every row; a data problem affects a few. Extra fields are ignored.
- **Job behaviour**: drift ends that kind with `SYNC_FAILED reason=contract_drift`, which the existing alert catches, and the job continues with the other kinds. Today the first failure ends the job. Rejected access still stops everything.
- **Alternatives considered**: a JSON Schema validator library (new dependency for a few type checks); generating models from the interface file (the file cannot be committed, and its types are inferred).

## R10. The check before the first connection

- **Decision**: `python -m job check`. It reads the first page of warehouses, products, variants and movements, then variant details until one has stock levels (variants with a positive total first, at most 20) and product supplier lists until one has a supplier (at most 20). That is at most 44 requests, taken from the same allowance without waiting for it. Results go to `contract_checks` and the log as field names, types and counts. Against any host that is not the local mock, a kind runs only with a passing or accepted check for the current shapes version. A kind with no example is `not_verifiable` and stays blocked until the owner repeats the check or accepts it with `--accept <kind>`. Accepting is safe because every collection still applies R9; a kind that `differs` cannot be accepted.
- **Rationale**: Reuses the job image, identity, allowlist and secret, so it needs no new entry point. The owner starts it by hand (runbook).

## R11. Showing status and issues

- **Decision**: Each job run ends by publishing a new event, `siweb.sync.status.v1`, to `inventory-in`. Inventory keeps it in `sync_status` and `sync_issues`, extends `GET /status/sources`, and adds `GET /sync-issues`.
- **Order**: the event, the issue list and its screen belong to US1, because problems found by the connector reach the review list only this way (US1, scenario 5). US5 adds the status table.
- **Rationale**: The connector has no web endpoint in Azure. Failed and partial runs publish nothing today, which is exactly when the owner needs to see something.
- **Alternatives considered**: deploying the connector as an app (another service that can reach the ERP token); reading its schema from the gateway (forbidden by AGENTS.md rule 9).

## R12. Simulated ERP

- **Decision**: The mock converts its internal dataset into the documented shapes when it answers. The generator and the local export loader keep their internal dataset, except for product type, unlimited stock and text identifiers. A test checks every mock answer against `contract/shapes.py`.
- **Rationale**: The conversion sits in one file, and the test stops the mock from drifting away from the documented shapes again.

## Open points

| # | Point | Handling until settled |
| --- | --- | --- |
| O1 | Real field names and types | R10 check before the first load |
| O2 | History depth, page size, behaviour at the limit (V3) | Resumable load; existing back-off |
| O3 | Share of the limit agreed with the other application (V6) | 500 per hour |
| O4 | Meaning of `price_tax_rate` for all products (V5) | Buyer's value wins; differences go to review |
| O5 | Memory and time to apply a first-night movement payload (up to 500 pages × 200 rows) in a 1 GiB, 10-minute worker | **Measured (T057, 2026-12-22)**: one synthetic payload of 100,000 movements, 2,000 variants, 3 warehouses, applied with `projections.apply.apply_payload` and followed by `demand.rebuild.rebuild`: 1.6 s in all (0.8 s to apply), peak resident memory 158 MiB, on SQLite on a developer laptop. Far below both limits, so payloads are not split. A PostgreSQL repeat could not run locally (the container engine refused published ports); the Compose pipeline test, which applies the full synthetic history on PostgreSQL, is the check before release |
| O6 | Whether workers can call inventory-service with their managed identity in Azure | Smoke test in quickstart step 6 |

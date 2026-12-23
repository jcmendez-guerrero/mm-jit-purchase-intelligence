# ADR-026: Event payload storage

- Status: proposed
- Date: 2026-12-22
- Deciders: owner, Agent 00

## Context and problem statement

Events carry a `payload_ref` (address and sha256) to a document stored outside the queue. In Azure, the connector writes these documents to Blob Storage, but the inventory, forecast and procurement workers read and write local files only. A blob address read as a file fails, and the dispatcher treats that failure as a poison message. Events between inventory, forecast and procurement point to files that exist only in the producer's container. Docker Compose hides this because all services share one volume. Collected data would therefore never reach stock, demand, forecasts or costs (feature 022, FR-026).

## Decision drivers

- Every processing step must read what the previous one produced, in Azure and locally.
- A temporary storage failure must be retried, not discarded.
- No new service, and cost inside the EUR 120/month budget.
- The raw ERP payload container keeps one writer (the connector).

## Considered options

1. One shared module (`mmi_common.blobs`) and one private container `event-payloads` for service events.
2. Payloads inside the queue messages.
3. One container per producing service.

## Decision outcome

Option 1. `blobs_from_env()` chooses a file store (`MMI_BLOB_ROOT`) or a managed-identity blob store (`MMI_BLOB_ACCOUNT_URL`, container `MMI_EVENT_CONTAINER`). Outside `dev`, having neither is a start-up error.

| Container | Writers | Readers |
| --- | --- | --- |
| `raw-payloads` | siweb-connector | inventory-service, procurement-service |
| `event-payloads` | inventory-service, forecast-service, procurement-service; siweb-cost-writer only when deployed | the same services |

- Private access only, lifecycle rule deleting blobs after 30 days.
- The reader accepts only its own storage account and these two containers; any other address is poison.
- A missing or foreign blob is poison; a network, permission or throttling error is raised so the message is retried.
- Payload names carry a content hash, so a second run on the same day never overwrites a document an unread message points to.
- The envelope sha256 still covers the bytes, which detects tampering by any of the writers.

Option 2 was rejected because queue messages are limited to 64 KiB and it would change every event contract. Option 3 was rejected because it needs more role assignments and adds no protection the checksum does not already give.

### Consequences

- Good: data flows between services in Azure, and the same code runs locally with files.
- Good: one container in the existing storage account; documents of a few hundred bytes to a few MiB, deleted after 30 days.
- Bad / residual risk: `event-payloads` has three or four writers where the raw container has one. The checksum in the message covers integrity, not availability: a writer could delete another's document, which is detected as a missing blob and goes to poison.

## Follow-up

- Feature 022 tasks T011 to T018 implement it; `infra/tests/test_blob_pipeline_e2e.py` checks the journey against Azurite.

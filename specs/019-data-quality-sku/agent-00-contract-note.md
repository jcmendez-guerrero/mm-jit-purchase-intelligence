# Agent 00 note: contract changes (feature 019, MMI-13)

For review in the feature PR. Added as `draft`; please confirm or change.

| Item | Change | Reason |
|---|---|---|
| `packages/contracts/dto/data_quality_review.v1.schema.json` | New schema; baseline copy added with `tools/update_baseline.py`; Python model generated | The review list (`GET /review` in inventory, `GET /api/data-quality/import-errors` at the gateway) had no published shape (rule 9) |
| `docs/architecture/integration/contract-matrix.json` | New `dto` entry `data_quality_review` v1, owner inventory-service, consumers api-bff and web, status draft; `contract-matrix.md` regenerated | Gate: every schema needs a matrix entry |

## Decisions to confirm

1. **`sku` is required and nullable** in each item. This is a new schema with no baseline, so there is no older producer to stay compatible with (unlike the scenario v1 schemas in PR 29).
2. **`variant_id` is optional** in each item. Inventory sends it service-to-service; the gateway's scrub removes it, so the browser's answer is the same document without it. Both validate.
3. **The endpoint entry** `GET /api/data-quality/import-errors` (owner agent-00, draft) is left as it is. Should it reference `data_quality_review` v1?
4. **The web field rename**: the screen read `movement_reason_raw`/`anomaly_codes`, which the service never sent. It now reads the producer's `reason`/`codes`. No other consumer is affected.

## Gates

`python -m gates run` (2026-12-10): contracts, isolation, integration, security and cost pass; e2e not run locally (needs `PLAYWRIGHT_BASE_URL`).

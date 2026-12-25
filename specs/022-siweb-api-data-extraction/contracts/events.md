# Contract: events

Register both through Agent 00 (`docs/architecture/integration/contract-matrix.json`) before code.

## `siweb.sync.completed.v1`: additive change

Envelope and kinds are unchanged. For kind `lots`, the stored document:

- carries one record per stock level: `{variant_id, warehouse_id, batch_number, expiry_date, on_hand, reserved, available}`;
- keeps the existing marker `{variant_id, quantity: 0}` for a variant confirmed to have no stock;
- leaves out a variant whose detail was unusable, so its stored lots are kept;
- keeps `allocated` out of the lot records: the total comes with kind `variants` as `total_allocated`;
- gains `variant_details`: `[{variant_id, product_id, sku, name, price_tax_rate, cost_tax_rate}]`.

For kind `supplier_costs`, the document gains `products_read`: the identifiers of the products whose supplier list was read successfully, including those with none. Without it, no link is marked as removed.

For kinds `warehouses`, `products` and `variants`, the document gains `ids_in_review` (identifiers the ERP listed whose row went to review) and `rows_without_id` (rows in review without a usable identifier). A product in `ids_in_review` is not missing; with `rows_without_id` above 0, no product is counted as missing that night.

An event older than the last one applied to the same item is ignored for that item: warehouses, products, variants, lots and tax rates in inventory; supplier lists (by product) and tax rates in procurement. The time compared is the envelope's `occurred_at`. Movements are always applied.

| Consumer | Uses |
| --- | --- |
| inventory-service | records; `variant_details` for the product's VAT rate when all its variants agree |
| procurement-service | `variant_details` (new); `records` of kind `supplier_costs` (as today, plus `supplier_reference` and `is_preferred`); `products_read` (new) |

## `siweb.sync.status.v1`: new

Producer: siweb-connector, at the end of every job run, including failed and blocked ones. Consumer: inventory-service (`inventory-in`).

```json
{
  "run_at": "2026-12-20T02:10:00Z",
  "part": 1,
  "parts": 1,
  "kinds": [
    {"kind": "movements", "state": "partial", "reason": "budget", "last_success_at": null,
     "cycle_started_at": "2026-12-20T00:05:00Z",
     "processed": 4000, "expected": 12000, "stored": 3990, "known": 0, "in_review": 10,
     "first_load_done": false}
  ],
  "issues": [
    {"kind": "lots", "entity": "variant", "external_id": "42", "variant_id": 42, "code": "unusable_stock_detail"}
  ]
}
```

- `kinds` always lists all six kinds. `issues` holds at most 500 entries. A run with more publishes several events with the same `run_at` and `kinds`, numbered by `part` and `parts`, so none is left out.
- Parts can arrive in any order. Each adds its own issues, and an event with the same `run_at` is not "older". An issue closed by cycle that then appears in a later part is opened again, so the order of arrival does not change the result.
- A movement rejected for its shape is an issue with kind `movements`, entity `movement`, its identifier and the code `malformed_record`.
- Once a kind that took several runs is complete, `processed`, `expected` and `cycle_started_at` describe the whole cycle, not its last run.
- No names, prices, free text or tax identifiers.
- Deploy inventory-service before the connector: an older consumer would reject the new type.

## Payload storage (all events)

| Setting | Local | Azure |
| --- | --- | --- |
| `MMI_BLOB_ROOT` | shared folder | not set |
| `MMI_BLOB_ACCOUNT_URL` | not set | storage account |
| `MMI_EVENT_CONTAINER` | not used | `event-payloads` |

- `raw-payloads`: the connector writes; inventory and procurement read (unchanged).
- `event-payloads`: inventory, forecast and procurement read and write; the cost writer too, only when it is deployed. Private, deleted after 30 days.
- The reader accepts only its own storage account and these two containers. Any other address is poison.
- Envelope and checksum rules are unchanged.

## Message age

| Events | Accepted for |
| --- | --- |
| `siweb.sync.completed.v1`, `siweb.sync.status.v1`, `inventory.snapshot.created.v1`, `inventory.demand.updated.v1`, `forecast.completed.v1` | 6 days (was 24 hours) |
| `procurement.cost.write_requested.v1` | 1 hour (unchanged) |
| Others | 24 hours (unchanged) |

A data event (first row) whose payload cannot be read because of a temporary failure is retried until this age, whatever the number of deliveries. The limit of 5 deliveries stays for failing handlers and for commands.

Messages and poison messages are sent without expiry. Older messages go to poison with the existing alert; recovery is described in [research R7](../research.md).

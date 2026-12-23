# Contract: ERP fields the connector depends on

Shapes version `1` (interface description 1.3.0). GET only. All paths are already on the [reader allowlist](../../001-mmi-purchase-intelligence/contracts/siweb-allowlist.md); this feature adds none. Required fields marked `?` may be null.

| Kind | Path under `/api/public/inventory` | Required | Used when present |
| --- | --- | --- | --- |
| warehouses | `/warehouses` | `id` int, `name` str | `is_active` bool |
| products | `/products` | `id` int, `name` str, `product_type` str | `unit_of_measure`, `brand`, `category` |
| variants | `/variants` | `id` int, `product_id` int, `sku` str?, `total_on_hand` number?, `is_infinite_stock` bool | `name`, `product_name`, `category`, `price_cents`, `reorder_point`, `total_reserved`, `total_allocated`, `total_available` |
| lots | `/variants/{id}` | `id` int, `product_id` int, `stock_levels` list, each with `warehouse_id` int?, `on_hand` number | `batch_number`, `expiry_date`, `reserved`, `allocated`, `available`, `price_tax_rate`, `cost_tax_rate`, `is_infinite_stock` |
| supplier_costs | `/products/{id}/suppliers` | `contact_id` int, `supplier_name` str, `purchase_cost_cents` number or numeric text? | `supplier_reference`, `currency`, `lead_time_days`, `min_order_qty`, `is_preferred` |
| movements | `/movements` | `id` int, `created_at` str, `variant_id` int, `quantity` number, `reason` str | `product_id`, `warehouse_id`, `movement_type`, `reference_type`, `reference_id` str, `reference_number`, `batch_number`, `expiry_date`, `unit_cost_cents` |

## Rules

- `quantity` and stock figures must be whole numbers. A fraction is a bad record, not rounded.
- `reason` outside the 15 documented values: review code `unknown_reason`, kept out of demand.
- `supplier_cif` and `notes` are removed before anything is stored or logged. Any other field not listed above is also removed from stored payloads, including `attributes` and `description`.
- The inactive-warehouse flag does not hide stock that a warehouse still holds.
- Drift and bad-record rules: [research R9](../research.md).
- `404` on a detail: the item is skipped with the issue `detail_not_found`, and the cycle continues.
- A successful supplier list is complete for its product: a known supplier missing from it, also in an empty list, has its link marked as removed. A failed answer, a `404`, an answer without its list or a list with a defective row changes no link.
- A list answer whose `data` is absent or not a list is drift, never an empty list. The entries of `stock_levels` are judged as rows of their own.
- A list row without a usable `id` goes to review as `malformed_record` and the rest continue; when no row has one, it is drift.
- An empty `stock_levels` with a zero or unlimited total means no lots. Empty with a positive total is `unusable_stock_detail`: the previous lots are kept.

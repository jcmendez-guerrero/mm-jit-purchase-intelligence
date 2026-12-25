# Contract: special-order routes

Gateway routes under `/api/special-orders`, forwarded to procurement-service under `/special-orders` with the caller's identity. Roles: `shop`, `buyer`, `admin` unless stated. All errors use the shared error envelope and Spanish keys in `es-ES.json`. Responses never contain phone, e-mail or blocked customer data.

| Method and path | Roles | Body / query | Result |
|---|---|---|---|
| GET `/api/special-orders` | shop, buyer, admin | `state`, `q` (SKU, product or active customer name), `page` (50 orders each) | `{orders, total, page}` with `special_order.v1` summaries |
| POST `/api/special-orders` | shop, buyer, admin | `Idempotency-Key` header; lines (`sku` or `description`, `qty`), `date_needed`. The customer is linked afterwards with PATCH | 201 `special_order.v1`; the draft proposal changes in the same transaction (R4); 422 `idempotency_key_reuse` when the key was used with other content |
| GET `/api/special-orders/products` | shop, buyer, admin | `q` (SKU or product name, 2 to 60 characters) | up to 20 `{sku, name}`; never the Siweb id (FR-002) |
| GET `/api/special-orders/products/stock` | shop, buyer, admin | `sku` | `{sku, stock: {available, as_of} or null}`, read before the order is saved (FR-005) |
| GET `/api/special-orders/{id}` | shop, buyer, admin | | `special_order.v1` with lines, states and allocations |
| PATCH `/api/special-orders/{id}` | shop, buyer, admin | `version`; line quantities, `date_needed` (null removes it, absent keeps it), customer link | 200; 409 `special_order_conflict` on a stale version or a closed order; 409 `special_order_line_locked` once ordered, or for a quantity below the units already ordered or in an approved proposal |
| POST `/api/special-orders/{id}/lines/{line_id}/link` | buyer, admin | `sku` | line moves from `pending_link` to `pending` |
| POST `/api/special-orders/{id}/lines/{line_id}/received` | shop, buyer, admin | `qty`, up to the units ordered and not received | manual receipt when matching failed, also for a line ordered in part; the supplier order counts the units as received too |
| POST `/api/special-orders/{id}/lines/{line_id}/handed-over` | shop, buyer, admin | | closes the order when it is the last open line; blocks customer data |
| POST `/api/special-orders/{id}/cancel` | shop, buyer, admin | `version`, optional line ids | warns when lines are already ordered (`special_order_already_ordered`, needs `confirm: true`) |
| GET `/api/special-orders/attention` | buyer, admin | | lines the buyer must act on, with units and reason: `pending_link`, `no_supplier_or_cost`, `product_inactive`, `uncovered`, `not_confirmed` (approved more than 7 days ago with no confirmed supplier order), or `no_customer` (cancelled after being ordered, listed for 30 days) (FR-010, FR-011) |
| GET `/api/customers/search` | shop, buyer, admin | `q` (name, phone or e-mail) | `customer_match.v1` list; 503 `customers_unavailable` while disabled |
| GET `/api/customers/status` | shop, buyer, admin | | `{enabled}`: false while `MMI_CUSTOMERS_ENABLED` is off, so the screen hides the customer controls |
| GET `/api/customers/{ref}` | shop, buyer, admin | | name, phone and e-mail read from Siweb for this request only; 404 `unknown_customer` marks the open orders of that customer `needs_review` |
| POST `/api/customers` | shop, buyer, admin, with fresh MFA | name and phone or e-mail; `confirm_no_duplicate` after a match was shown | 201 `{customer_ref, name}`; 409 `customer_probable_duplicate` with matches; 403 `auth_mfa_stale` when stale |
| POST `/api/admin/customers/{ref}/erasure` | admin, with fresh MFA | | blocks the customer in all their orders (FR-018) |
| POST `/api/admin/special-orders/{id}/customer` | admin, with fresh MFA | `reason` (legal claim or authority request) | the blocked name and reference, audited |

Proposal routes: `proposal_line.v1` gains `special_order_qty`; line detail lists `special_orders: [{order_id, qty, registered_at}]`. A buyer edit that leaves special orders uncovered returns them in `uncovered_special_orders` (FR-011). POST `/api/proposals/{id}/orders/{supplier_id}/confirm` (buyer) takes `lines: [{line_id, qty, cost_with_recargo}]`, and each supplier group of the proposal gives its `confirmed_at`.

Second factor: `GET /api/auth/login?renew=1` asks Entra for a new sign-in, meant for another tab. It ends at `/segundo-factor`, keeps the session's CSRF token so the first tab goes on working, and changes nothing when the account is another one or the second factor is not fresh (`?error=1`).

New error keys: `special_order_conflict`, `special_order_line_locked`, `special_order_already_ordered`, `special_order_invalid_line`, `customers_unavailable`, `unknown_customer`, `customer_probable_duplicate`, `customer_blocked`. `idempotency_key_reuse` already existed.

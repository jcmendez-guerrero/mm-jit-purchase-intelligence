# Data Model: Customer Special Orders

All tables live in the procurement-service schema (migration `0015_special_orders`). Timestamps are UTC with time zone. Siweb stays the only customer list; the application keeps only the reference and name listed below.

## special_orders

| Column | Type | Rules |
|---|---|---|
| id | string(36), PK | UUID |
| version | int | optimistic concurrency; a stale value gets 409 `special_order_conflict` |
| registered_by | string(120) | user id |
| registered_at | timestamptz | |
| date_needed | date, null | optional |
| customer_ref | int, null | Siweb contact id; null when there is no customer or after deletion |
| customer_name | string(120), null | as shown in Siweb at link time; null after deletion |
| customer_state | string(12) | `none`, `active`, `blocked`, `deleted`, `needs_review` |
| blocked_at | timestamptz, null | set when the order closes or on an erasure request |
| closed_at | timestamptz, null | set when every line is handed over or cancelled |
| idempotency_key, idempotency_hash | string(80), string(64), null | the key of the registration and the SHA-256 of its request; the same key with other content is refused (migration `0017`) |
| updated_by, updated_at | string(120), timestamptz | |

Indexes: `(customer_ref)` for erasure, `(closed_at)` for retention, `(customer_state)`.

Rules: `customer_ref` and `customer_name` are both set or both null. With `customer_state` `blocked`, they are excluded from every list, search, filter and gateway response except the audited administrator view. Retention sets both to null and the state to `deleted` 5 years after `closed_at`. Phone, e-mail and any other contact field are never stored.

## special_order_lines

| Column | Type | Rules |
|---|---|---|
| id | string(36), PK | |
| order_id | FK special_orders | |
| variant_id | int, null | null while the product is uncatalogued |
| description | string(120), null | short product name, only when `variant_id` is null; cleared when a SKU is linked; never logged, exported, sent in events or used in decisions |
| qty | int | at least 1; editable until the line is ordered, never below the units ordered or in an approved proposal |
| state | string(14) | see transitions |
| ordered_qty, received_qty, handed_over_qty | int | default 0; each never above `qty` |
| flags | json | stored: `uncovered`, `partly_ordered`; computed on read: `product_inactive` (from `product_refs.status`), `customer_review` (from `customer_state` `needs_review`) |
| state_changed_by, state_changed_at | string(120), timestamptz | |

Exactly one of `variant_id` and `description` is set.

### Line states

```text
pending_link --link SKU--> pending
pending --included in a draft--> in_proposal
in_proposal --line reduced or draft superseded--> pending
in_proposal --supplier order confirmed--> ordered
pending or in_proposal --quantity lowered to the units ordered--> ordered, or received when they are here
ordered --receipt matched, or marked by a user--> received
received --handed over--> handed_over
any state before handed_over --cancel--> cancelled
```

Cancelling an `ordered` line warns the user; the buyer then sees those units as having no customer. Partial receipts cover the oldest orders first; the rest stay `ordered`. The order closes when every line is `handed_over` or `cancelled`.

## special_order_allocations

Which proposal line and supplier order cover which units.

| Column | Type | Rules |
|---|---|---|
| line_id | FK special_order_lines, PK part | |
| proposal_id | string(36), PK part | |
| variant_id | int | |
| qty | int | units of this order in the proposal line |
| inbound_order_id | string(36), null | set by `confirm_order` |

A unit is allocated to at most one non-superseded proposal; once `inbound_order_id` is set, the unit is never added to a later proposal (FR-012).

## Changes to existing tables

| Table | Change |
|---|---|
| `inbound_order_lines` | add `manual_qty int not null default 0` and `manual_at timestamptz null` (migration `0017`): received units a person marked by hand that no stock movement has confirmed yet. `received_qty` includes them. A movement in the next 14 days confirms them first and gives those units to no other order |
| `proposal_lines` | add `special_order_qty int not null default 0`; `qty` stays the total |
| `proposals` | add `edited_by json not null default []`: every user who edited the proposal; approval excludes them all (research R4) |
| `user_roles` (mirror) | accepts the role value `shop` |

`ProposalInputs` and `VariantInput` gain `special_qty` (hashed); the explanation JSON of a line gains `special_orders: [{order_id, qty, registered_at}]` with no customer data, and `special_base`, the calculated quantity before the special units. `product_refs` gains `status` (`active` or `discontinued`), copied from inventory-service when a proposal is generated.

## Audit entries (`audit_events`)

`entity = special_order`. Actions: `created`, `edited`, `received`, `uncovered_released`, `customer_missing`, `line_linked`, `state_changed`, `cancelled`, `customer_linked`, `customer_blocked`, `customer_viewed` (with reason), `customer_deleted` (retention, with count). `before` and `after` may hold `customer_ref`, never the name, phone or e-mail. The creation of a customer in Siweb is recorded by siweb-cost-writer, which makes the call: action `contact.created`, with the contact reference only.

## Relationships

```text
special_orders 1--n special_order_lines 1--n special_order_allocations n--1 proposal_lines (by proposal_id, variant_id)
special_order_allocations n--1 inbound_orders (after confirmation)
special_orders n--1 Siweb contact (customer_ref, by reference only)
```

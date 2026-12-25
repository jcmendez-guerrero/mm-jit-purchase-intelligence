# Quickstart: validating customer special orders

Prerequisites: Docker compose stack from `infra/compose.yaml`, Python 3.12 environment, Node with Playwright browsers; synthetic orders and customers only (`packages/testing`). Never point any of this at a real Siweb host.

1. **Domain tests** (from `services/procurement-service`): special-order states, draft updates (line added, quantity raised, self-approval still refused), `on_request` products included only with open orders, partial receipts covering the oldest orders, received units not counted as stock, retention (block at closing, deletion after 5 years with a frozen clock). Expect green.
2. **Writer tests** (from `services/siweb-cost-writer`): every contact route refuses while disabled or while paths are `TBD`; with the mock enabled, a creation without fresh MFA or without a recent lookup is refused; a retried creation returns the existing contact; the cost allowlist tests are unchanged.
3. **Gateway tests** (from `services/api-bff`): a `shop`-only user can reach the special-order routes and gets 403 on proposals, costs, suppliers and the dashboard; no response contains phone, e-mail or blocked customer data.
4. **Boundary checks**: `infra/tests/test_erp_boundary.py` and the security-abuse tests stay green; a log scan of a full journey finds no synthetic customer name, phone or e-mail.
5. **Gates**: from `scripts/`, run `python -m gates run` (required: contracts change).
6. **End-to-end** (compose stack, Playwright): as `shop`, register an order for a catalogued product and one uncatalogued → see both in "Pedidos" → as buyer, link the SKU and open the draft proposal: the special quantity is shown apart from the calculated one → confirm the supplier order → simulate a partial receipt → oldest order is received → hand it over → the customer shows "Datos bloqueados". With the mock contacts enabled, repeat with a new customer: a probable duplicate is shown first and a stale second factor is asked for again without losing typed data. All text Spanish, Spanish dates.
7. **Evidence**: screenshots of the journey (synthetic data only) in the PR description.

Contracts and data model: [contracts/special-orders-api.md](contracts/special-orders-api.md), [contracts/siweb-contacts-internal.md](contracts/siweb-contacts-internal.md), [data-model.md](data-model.md).

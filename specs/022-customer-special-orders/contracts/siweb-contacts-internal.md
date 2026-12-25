# Contract: internal Siweb contact routes (siweb-cost-writer)

Internal-ingress routes on the `siweb-cost-writer` HTTP entrypoint. Only procurement-service may call them, with a service token for the writer audience. Every route refuses with 503 `customers_unavailable` while `MMI_CUSTOMERS_ENABLED` is off or while the matching Siweb path is `TBD` in `siweb-allowlist.md`. The outbound Siweb paths are the Gate 0 results recorded there (research R12); until then no request is built.

| Route | Purpose | Outbound Siweb call (after Gate 0) |
|---|---|---|
| GET `/internal/contacts/search?q=` | customers matching a name, phone or e-mail; suppliers removed | contact search (C1) |
| GET `/internal/contacts/{ref}` | name, phone and e-mail of one customer | contact detail (C2) |
| POST `/internal/contacts` | create one customer; body `{name, phone?, email?, actor_ref, mfa_auth_time, lookup_done_at}` | contact creation (C3, C4) |

Rules enforced in the writer, before any request is built:

1. Host allowlist and the contact path allowlist in `src/contacts/allowlist.py`; the cost allowlist is not touched.
2. Creation: exactly one contact, name plus at least one of phone or e-mail, `mfa_auth_time` within 5 minutes, and a duplicate lookup within the last 5 minutes. Never an update, merge or delete; never a supplier.
3. After a timeout or unclear answer, the writer searches again before any retry and returns the existing contact only when the name matches as well as the phone or e-mail: a shared phone is not the same person.
4. Responses carry only the fields listed; nothing else from Siweb is passed on. Request and response bodies are never logged, and access logs drop the query string, which carries the search text.
5. Audit (writer hash chain): actor reference, time, operation, outcome (created, refused or failed, with its code) and resulting `customer_ref`; never the name, phone or e-mail.

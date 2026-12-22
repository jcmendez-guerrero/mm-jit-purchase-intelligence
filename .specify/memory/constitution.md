<!--
Sync Impact Report
Version change: 1.5.0 -> 1.6.0 (MINOR: customer creation documented as the first further Siweb
  update, a purpose-limited contact read, and a new customer personal-data clause)
Modified principles:
  - I. Least-Privilege Integrations (on-demand customer lookup; customer creation for a special
    order, with stricter rules than other further operations: recent second factor, review by the
    person registering the order, and no personal data in the audit)
  - II. Privacy and Synthetic Data (adds purpose, minimisation, visibility and retention limits
    for customer personal data)
  - III. Explainable and Human-Controlled Purchasing (a special order never approves a purchase)
Added sections: none
Removed sections: none
Rationale: feature MMI 022 (specs/022-customer-special-orders, clarification session
  2026-12-20). Products bought on request must reach the weekly proposal and be linked to the
  customer who asked. The owner chose Siweb as the only customer list, for lookup and creation.
Compatibility: the rules of 1.5.0 are unchanged. This text was drafted as 1.4.0 on the feature 022
  branch, which was never merged on its own, and is reconciled here with 1.5.0.
Follow-up TODOs:
  - Resolved 2026-12-20 (owner): the recent second factor also applies when a shop employee
    creates a customer
  - Resolved 2026-12-21 (owner): customer data is blocked when the order closes or on an erasure
    request, and deleted 5 years after the order closes. Basis: the general limitation period for
    civil claims (Spanish Civil Code, art. 1964.2). Privacy adviser to confirm before real data is
    used: that basis, and the moment of blocking
  - Gate 0: confirm the contact lookup and creation operations, whether customers can be told
    apart from suppliers, and whether a name with a phone or e-mail is enough; verify creation
    on a non-production record. Until then no customer creation is permitted
  - TODO(RATIFICATION_DATE): still open (see 1.2.0 note)
-->
<!--
Sync Impact Report
Version change: 1.3.0 -> 1.5.0 (MINOR: materially expanded guidance; whatever complied with 1.3.0
  still complies. 1.4.0 is skipped because the unmerged feature 022 branch already uses it)
Modified principles:
  - I. Least-Privilege Integrations (the closed list of two Siweb writes becomes a documented
    write allowlist; reads may be added by specification; deletions, invoices, tickets and
    accounting stay forbidden; no recent second factor for newly documented operations)
  - III. Explainable and Human-Controlled Purchasing (permitted writes now refer to Principle I)
Added sections: none
Removed sections: none
Modified sections: Additional Constraints (outbound allowlist refers to the write allowlist)
Rationale: owner decision 2026-12-22. The system must be able to read from and update Siweb
  without a constitution amendment for each operation. Human review and audit stay mandatory.
Compatibility: the rules for the supplier-cost and note-block writes are unchanged, including the
  recent second factor. No new operation is enabled by this amendment.
Follow-up TODOs:
  - Done 2026-12-22: AGENTS.md rule 3, specs/001-mmi-purchase-intelligence/contracts/
    siweb-allowlist.md, ADR-006, ADR-019 and docs/architecture/implementation-plan.md aligned
  - Reconcile with the 1.4.0 text of feature 022 when either branch merges: keep its customer
    personal-data clause and its customer-creation rules, including the recent second factor
  - Gate 0 for the supplier note write is still open (see 1.3.0 note)
  - TODO(RATIFICATION_DATE): still open (see 1.2.0 note)
-->
<!--
Sync Impact Report
Version change: 1.2.0 -> 1.3.0 (MINOR: one additional permitted Siweb write, a narrowed notes
  rule, and a new local-only real-data loading clause)
Modified principles:
  - I. Least-Privilege Integrations (second permitted write: the app-owned supplier-conditions
    block in the supplier note, with read-merge-write, concurrency, marker and gating rules;
    the closed allowlist now contains exactly two operations)
  - II. Privacy and Synthetic Data (adds the local-only loader clause for real exports)
  - III. Explainable and Human-Controlled Purchasing (notes rule narrowed; permitted writes
    now refer to both operations in Principle I)
Added sections: none
Removed sections: none
Modified sections: Additional Constraints (outbound allowlist now lists both writes)
Rationale: feature MMI 004 (specs/004-local-test-data-suppliers, clarification session
  2026-11-08, FR-027 to FR-032 and FR-022 to FR-026). The ERP holds only payment terms for a
  supplier; lead time, minimums and delivery conditions are owned by the app and mirrored in the
  ERP note so other tools and the ERP console see them. Owner decision 2026-11-08.
Follow-up TODOs:
  - Update AGENTS.md rules 3 and 7 and specs/001-mmi-purchase-intelligence/contracts/
    siweb-allowlist.md to match this version (deferred, outside this command's scope)
  - Gate 0: confirm the exact ERP operation and field that carries the supplier note and verify
    it on a non-production record (same gate as T135); until then no note write is permitted
  - TODO(RATIFICATION_DATE): still open (see 1.2.0 note); the owner accepted this text on
    2026-11-08, the formal merge date is set when the pull request is merged
-->
<!--
Sync Impact Report
Version change: 1.1.0 -> 1.2.0 (MINOR: materially expanded guidance in Principle I, plus a
  matching clarification in Principle III)
Modified principles:
  - I. Least-Privilege Integrations (conditions and value of the single permitted Siweb write:
    created at receipt matching or at buyer entry for a pair with no Siweb cost; value is the
    median of Recargo-inclusive lot acquisition costs; margin check; admin override; fresh
    second factor and writer checks always apply)
  - III. Explainable and Human-Controlled Purchasing (refers to the human-initiated,
    buyer-reviewed update, including its median value and admin override)
Added sections: none
Removed sections: none
Modified sections: Additional Constraints (states that the value rules do not widen the
  outbound allowlist)
Rationale: feature MMI 002 (specs/002-mmi-operational-console, FR-040 to FR-044, Jira KAN-34).
  The ERP holds one unit cost per supplier while lots can differ in acquisition cost, and ERP
  stock movements carry the retail price (PVP), not cost. MMI keeps its own per-lot acquisition
  cost record, and the value sent to the ERP is the median of those lot costs.
Follow-up TODOs:
  - TODO(RATIFICATION_DATE): confirm formal adoption date (still open; the owner accepted the text as drafted on 2026-11-06, the formal merge date is set when the pull request is merged)
  - Resolved 2026-11-05 (owner): the admin who sets an override MUST NOT release it
  - Done 2026-11-06: ADR-006 and docs/architecture/implementation-plan.md describe the median value,
    margin check and admin override
  - Note in specs/002-mmi-operational-console that scenarios 4c and 4d of
    specs/001-mmi-purchase-intelligence are superseded for the cost value and timing
  - Close task T064 in specs/002-mmi-operational-console/tasks.md after this amendment is
    reviewed and merged
-->
<!--
Sync Impact Report
Version change: 1.0.0 -> 1.1.0 (MINOR: materially expanded guidance in two principles)
Modified principles:
  - I. Least-Privilege Integrations (adds one narrowly scoped, human-initiated Siweb write)
  - III. Explainable and Human-Controlled Purchasing (clarifies the permitted write)
Added sections: none
Removed sections: none
Modified sections: Additional Constraints (outbound allowlist now includes the single write)
Rationale: user decision 2026-11-04 during clarification of
  specs/001-mmi-purchase-intelligence (FR-040 to FR-043): the buyer enters or confirms
  supplier costs and the ERP must reflect them.
Follow-up TODOs:
  - TODO(RATIFICATION_DATE): confirm formal adoption date
  - Update ADR-006 and the decisions log in docs/architecture/implementation-plan.md
    (they still state that all Siweb writes are blocked)
-->
# Mundo Mascotix Intelligence Constitution

## Core Principles

### I. Least-Privilege Integrations
External integrations MUST enforce host, path, and HTTP-method allowlists before sending
requests. The Siweb connector MUST be read-only and refuse every method or path outside its
documented GET allowlist. A read MAY be added to that allowlist when a feature specification
documents its path and purpose.

Siweb updates MUST go through the separate writer, never the connector. The writer MAY perform:
(1) the supplier-cost update on a product (the Siweb
`PUT /inventory/products/{id}/suppliers/{contact_id}` operation);
(2) the update of the app-owned conditions block in a supplier's note; and
(3) any other create or update operation documented under the rules below. Creating a customer
contact for a special order is one of these, with stricter rules of its own, defined below.
All of them are human-initiated and human-reviewed.

An operation of type (3) MUST NOT be sent until all of these hold:
- a feature specification and the write allowlist document its method, path, purpose, the only
  fields it may change, and its pre-write checks;
- contract tests prove that the documented operation is accepted and that any other field,
  method or path is refused;
- it has been verified on a non-production record.

Deletions, and any write to invoices, tickets or accounting, are forbidden and MUST NOT be added
to the write allowlist without amending this constitution.

A cost update request MUST be created only:
- when goods are received and matched to a confirmed supplier order; or
- when the buyer enters a cost for a product-supplier pair that has no cost in Siweb.

The value sent MUST be the median of the Recargo-inclusive acquisition costs of that pair's
lot entries with remaining stock: a plain (unweighted) median, the mean of the two middle
values when the count is even, computed with exact decimals and rounded half-up to whole
cents. When Siweb has no cost and no lot exists, the cost entered by the buyer is the value.
When no entry has remaining stock, no request MUST be created.

Before release, a margin check MUST be computed as margin = 1 - (Recargo-inclusive cost / PVP).
A margin below 15% MUST block the release unless an admin overrides it; other margin limits
only flag and explain. An admin MAY replace the median with a value of their own judgement
only for a flagged or blocked update, with a mandatory written reason and explanatory tips
shown, and the audit record MUST hold the median, the chosen value, the margins before and
after, who, and when.
The admin who sets an override MUST NOT be the person who releases it; a different buyer MUST
release it.

The supplier-conditions note write is permitted only for conditions that Siweb has no field
for and the application owns (lead time, minimum order value or quantity, free-delivery
threshold, delivery charge, order days). The application is the source of truth for them. The
write MUST maintain one delimited, versioned, machine-readable block inside the supplier's
note and MUST:
- target a single supplier per request, and be refused for any other target;
- read the current note immediately before writing, replace or append only its own block, and
  leave every character outside the block unchanged;
- be refused, with a review item raised, when the block markers are damaged or duplicated or
  when the note changed between the read and the write;
- be limited to the operation and field confirmed in Gate 0 and verified on a non-production
  record before any write reaches the real ERP; until then it MUST NOT be sent.

Customer contacts MAY be read only to find, or show the contact details of, the customer of a
special order, on request of a signed-in person allowed to manage special orders. Such reads
MUST be limited to the contact lookup paths documented in the GET allowlist, MUST NOT run as a
bulk or scheduled collection, and MUST NOT offer suppliers as customers.

The customer-creation write is permitted only while a person allowed to manage special orders
(shop employee, buyer or admin) is registering or editing one. It MUST:
- create a single customer contact per request, holding only a name and at least one of phone
  or e-mail;
- be preceded by a check for an existing customer with the same phone or e-mail, whose result
  is shown to that person;
- after an unclear outcome, be repeated only once a new lookup shows that the customer was not
  created;
- never update, merge or delete an existing contact, and never create a supplier;
- be limited to the operation and fields confirmed in Gate 0 and verified on a non-production
  record before any write reaches the real ERP; until then it MUST NOT be sent.

Every Siweb write MUST:
- use an identity and permissions separate from the read-only collection;
- pass through a closed allowlist containing only the documented operations, refusing by default;
- be shown for review before it is sent: to the buyer or admin or, for a customer creation, to
  the person registering the order;
- pass the writer's own pre-write checks and, for a cost update, override, note block or
  customer creation, require a second factor authenticated recently; other operations of type (3)
  do not require it;
- leave an audit record of who, when, previous value, new value, and outcome; for a customer
  creation the record MUST hold the resulting contact reference instead of the values, so that
  no personal data is copied into the audit;
- be retried visibly on failure and never silently dropped.

Any other Siweb write MUST be refused before a request is built. Secrets MUST be stored in
Azure Key Vault and accessed only by the identity that needs them; credentials, tokens, and
environment-specific identifiers MUST NOT be committed to the repository. This limits the
impact of the shared full-scope Siweb token.

### II. Privacy and Synthetic Data
Local development, tests, and CI MUST use synthetic data only. Real Siweb exports, raw API
responses, personal data, supplier tax identifiers, free-text notes, and real commercial
records MUST NOT be committed or used as fixtures. Collection and retention MUST be limited
to documented business needs; fields not required for those needs MUST be discarded before
storage. Sanitized contract examples and aggregate patterns MAY inform synthetic fixtures,
but real rows and identifiers MUST never be copied.

Customer personal data MAY be processed only to manage special orders. Siweb is the only
customer list. The application MUST store no more than the customer's Siweb reference and name
with the order, MUST discard every other contact field after use, and MUST NOT request or store
customer tax identifiers, addresses, prescriptions or animal health data. Customer data MUST be
visible only to people allowed to manage special orders, MUST NOT appear in exports, logs,
queues or forecasts. It MUST be blocked when the order closes or, in all of that customer's
orders, when the customer asks for its erasure under the applicable data-protection law (GDPR and
the Spanish LOPDGDD). Blocked data MUST be hidden from daily use and opened only by an
administrator, with a recorded reason, for a legal claim or a request from a competent authority.
It MUST be deleted from an order 5 years after the order closes.

The owner's real exports (inventory, stock movements, suppliers) MAY be loaded only on a
local machine, through a local-only loader (a command, and a screen upload available only in
the local environment) that reads from a private, version-control-ignored folder. The loader
MUST be absent or disabled in every cloud configuration, MUST refuse and record any attempt to
use it there, and MUST NOT send, store or back up real data outside the local machine or use
it in Azure. Committed fixtures and automated tests MUST remain synthetic.

### III. Explainable and Human-Controlled Purchasing
Purchasing recommendations MUST be reproducible from identified inputs, rules, and data
provenance. Monetary values MUST use decimal arithmetic, and supplier costs MUST retain
their source, verification time, and version. Free-text notes MUST NOT be stored, logged,
displayed or used in decisions; the only exception is the transient, in-memory handling by the
writer defined in Principle I, solely to preserve note content outside the application's own
block and to read that block for discrepancy detection, with only a "has note" indicator
retained. The system MUST explain recommendations and require human approval for
purchase actions. It MUST NOT autonomously write to Siweb, approve its own proposals, or
perform any Siweb write other than the human-initiated, reviewed writes permitted by
Principle I. A special order is a request: it MUST NOT approve a purchase or change a
submitted or approved proposal. Approval controls
MUST separate proposal creation from approval.

### IV. Contract-First Service Boundaries
Services MUST communicate through explicit, versioned contracts. Shared JSON Schema
contracts MUST be the source for generated Python/Pydantic and TypeScript types where
applicable. Each service MUST own its database schema, role, and migrations; service-to-
service access MUST use authenticated, audience-scoped identities. Asynchronous message
processing MUST be idempotent and validate message schema and integrity. These boundaries
allow services to evolve independently without hiding incompatible changes.

### V. Testable, Observable, and Cost-Bounded Delivery
Changes MUST include automated tests for their behavior and affected contracts. Tests MUST
cover security boundaries, data-quality failures, and retry or duplicate handling where
applicable. Services and jobs MUST emit operational signals sufficient to detect failures,
quota use, and budget impact without logging secrets or unnecessary personal data. Workloads
MUST respect the shared monthly budget, scale-to-zero and replica/job caps; new shared
infrastructure requires a documented decision and cost justification.

## Additional Constraints

- The planned application is a monorepo with Python services, a React/TypeScript SPA,
  PostgreSQL, and Azure hosting. Infrastructure as Code uses Bicep unless an amended
  architecture decision adopts another tool.
- The Siweb integration MUST restrict outbound traffic to the approved Siweb host, the
  allowlisted read-only API paths, and the write operations documented in the write allowlist
  under Principle I. The value rules in Principle I (median, margin check, admin override) do
  not widen this allowlist.
  Tests MUST prove that every other method and path is refused before a request is sent.
  Rate use MUST remain within the agreed per-application share of the shared limit.
- PostgreSQL data MUST be isolated by service schema and role. Database migrations MUST be
  versioned and attributable to the owning service.
- Azure resources MUST reuse the existing database server, container environment, registry,
  Key Vault, and monitoring resources when feasible and within their approved capacity.
  Exceptions require a documented architecture decision and cost review.
- Public repository content MUST be limited to code, generic documentation, templates,
  and synthetic fixtures. Real product, supplier, price, quantity, tenant, subscription,
  resource, or network details MUST NOT be committed.
- Forecasting and procurement recommendations MUST preserve data-quality errors for review;
  malformed or ambiguous source data MUST NOT be silently normalized into trusted input.

## Development Workflow

- Before implementation, resolve applicable Gate 0 prerequisites and record material
  architecture decisions. Unverified external API behavior MUST be represented as an
  explicit assumption and validated before production use.
- Changes to shared schemas or service interfaces MUST include contract tests and a
  compatibility review. Breaking changes MUST define a migration or coordinated rollout.
- Tests and local development MUST run with synthetic fixtures and without Azure credentials.
  CI MUST run relevant tests, contract validation, secret scanning, and dependency or
  container security checks for the changed components.
- Production deployment MUST use pinned dependencies or artifacts, OIDC-based deployment
  identity, and manual approval. A backup restore drill and operational runbooks are
  required before production operation.
- Pull requests MUST explain relevant data, security, cost, and contract impacts. Reviewers
  MUST verify conformance to this constitution and the applicable architecture decisions.

## Governance

This constitution governs project design and delivery and takes precedence over conflicting
repository practices. Repository maintainers may amend it through a reviewed pull request
that records the rationale, affected principles, compatibility or migration impact, and
required follow-up work. Material changes to accepted architecture decisions MUST also be
recorded in the architecture decision log.

The constitution uses semantic versioning. A MAJOR increment denotes a backward-incompatible
change to governance or a redefinition/removal of a principle; a MINOR increment denotes a
new principle, section, or materially expanded requirement; a PATCH increment denotes
clarification or non-semantic wording changes. Pull request authors and reviewers MUST
assess compliance during planning and review; unresolved violations require an explicit
exception documented with rationale, owner, and review date.

**Version**: 1.6.0 | **Ratified**: TODO(RATIFICATION_DATE): confirm formal adoption date | **Last Amended**: 2026-12-22

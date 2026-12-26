# Architecture Decision Records

Format: [MADR](https://adr.github.io/madr/) (see `template.md`). Full register and open items: `docs/architecture/implementation-plan.md` §6.

| ADR | Title | Status |
|---|---|---|
| [001](001-record-decisions.md) | Record decisions (MADR) | Proposed |
| [002](002-iac-bicep-terraform-ready.md) | IaC: Bicep now, Terraform-ready | Accepted |
| 003 | PostgreSQL reuse, per-service schema | Proposed (not yet written) |
| 004 | Compute: Container Apps, scale-to-zero | Proposed (not yet written) |
| [005](005-siweb-rate-budget.md) | Siweb shared rate-limit budget (amended by feature 022) | Proposed |
| [006](006-siweb-access-control.md) | Siweb access control (amended: single cost write) | Proposed |
| 007–011, 013–016 | See implementation plan | Proposed / deferred (not yet written) |
| [012](012-demand-from-movements.md) | Demand from movements | Accepted |
| [017](017-public-repo-data-policy.md) | Public-repository data policy | Proposed |
| [018](018-configuration-ownership.md) | Ownership of operational configuration and durable roles | Proposed |
| [019](019-override-precedence.md) | Precedence: ERP facts, local overrides, estimates | Proposed |
| [020](020-seed-provenance.md) | Predictive seed datasets, provenance, activation | Proposed |
| [021](021-contract-versioning.md) | Contract versioning and deprecation | Accepted |
| [022](022-integration-branch.md) | Integration branch, drop-and-continue and agent auto-fix | Accepted |
| [023](023-gateway-boundaries.md) | Gateway orchestrates, domains own business rules | Accepted |
| [024](024-exchange-rates.md) | Exchange rates for suppliers in another currency (Frankfurter, ECB) | Accepted |
| [025](025-gateway-signed-user-tokens.md) | The gateway signs the user tokens it sends to services | Accepted |
| [026](026-event-payload-storage.md) | Event payload storage (shared blob module, `event-payloads` container) | Proposed |
| [027](027-workload-and-service-identity.md) | Workload identity, service-to-service access and deployment verification | Accepted |

Status changes after Gate 0 are recorded here (task T131).

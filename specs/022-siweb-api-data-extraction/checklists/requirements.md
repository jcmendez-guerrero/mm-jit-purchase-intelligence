# Specification Quality Checklist: Real ERP data for forecasts (Siweb360 documented interface)

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-12-20
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details (languages, frameworks, APIs)
- [x] Focused on user value and business needs
- [x] Written for non-technical stakeholders
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No [NEEDS CLARIFICATION] markers remain
- [x] Requirements are testable and unambiguous
- [x] Success criteria are measurable
- [x] Success criteria are technology-agnostic (no implementation details)
- [x] All acceptance scenarios are defined
- [x] Edge cases are identified
- [x] Scope is clearly bounded
- [x] Dependencies and assumptions identified

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows
- [x] Feature meets measurable outcomes defined in Success Criteria
- [x] No implementation details leak into specification

## Notes

- Validated 2026-12-20, all items pass, no clarification markers. The Context table and FR-002 name ERP data sources in business terms because the differences between them are the reason for the feature.
- Two scope defaults for the owner to confirm: the contact directory stays excluded (suppliers come from product links), and a buyer-set tax rate wins over the ERP's.
- Pointers for planning (verified in code on 2026-12-20):
  - Lots: `services/siweb-connector/src/sync/per_item.py` reads the `/lots` path; `_lot_row` in `services/inventory-service/src/projections/apply.py` returns nothing when no quantity is present, then `_lots` deletes the variant's stored lots.
  - Unlimited stock, service mark, tax rate, unit and pack size: `_variants` and `_products` in the same `apply.py`.
  - Text document identifiers: `int(raw["reference_id"])` in `services/siweb-connector/src/mapping/normalise.py` and in `_movement_row` of `apply.py`.
  - The variant detail carries both stock levels and tax rates, so one request per variant can serve FR-002 and FR-012; it is already on the allowlist.
  - Simulated ERP: `packages/testing/src/siweb_mock/app.py` and `packages/testing/src/generator/dataset.py`.
  - Schedule: `connectorCron` in `infra/bicep/main.bicep`.
- Updated 2026-12-20 during planning: FR-026 added and the forecast dependency corrected (see research R7).

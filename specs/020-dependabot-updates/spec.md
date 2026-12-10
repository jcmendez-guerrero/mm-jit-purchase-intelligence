# Feature Specification: Apply open Dependabot updates

**Feature Branch**: `020-dependabot-updates`
**Created**: 2026-12-10
**Status**: Draft
**Input**: User description: "check all the dependabot already opened Prs and implement their fixes"

## Context

Eight Dependabot pull requests are open against `main` (checked 2026-12-10). Four pass every check. The other four fail the web check because each is a major version jump that needs companion changes Dependabot cannot make on its own.

| PR | Update | Area | Checks today |
|----|--------|------|--------------|
| #4 | actions/upload-artifact 4.6.2 → 7.0.2 | CI workflows | pass |
| #23 | azure/login 2.3.1 → 3.1.0 | deploy workflow | pass |
| #34 | astral-sh/setup-uv 10.3.3 → 10.4.2 | CI workflows | pass |
| #11 | i18next 23.16.8 → 26.6.0 | web app (runtime) | pass |
| #9 | react-i18next 15.7.4 → 18.0.1 | web app (runtime) | web fails |
| #10 | @eslint/js 9.39.5 → 10.0.1 | web app (lint tooling) | web fails |
| #8 | @vitejs/plugin-react 4.7.0 → 6.1.2 | web app (build tooling) | web fails |
| #7 | typescript 5.9.3 → 7.0.2 | web app (type checking) | web fails |

## User Scenarios & Testing *(mandatory)*

The "users" of this feature are the repository maintainer and reviewers: the people who keep the build healthy and decide what merges.

### User Story 1 - Land the updates that already pass (Priority: P1)

The maintainer gets the four updates that pass every check (#4, #23, #34, #11) onto `main` in one reviewed change, so the CI, deploy and translation-library pins stop drifting.

**Why this priority**: No companion work needed, immediate maintenance value, and it halves the open-PR list.

**Independent Test**: Apply only these four updates on a branch; every existing check passes and the web app still shows Spanish text everywhere it did before.

**Acceptance Scenarios**:

1. **Given** the four passing updates applied together, **When** the full check suite runs, **Then** every check that passes on `main` today still passes.
2. **Given** the translation library update (#11), **When** a user opens any screen, **Then** all text, dates, numbers and EUR amounts render in Spanish (es-ES) as before, with no raw translation keys visible.
3. **Given** the deploy-login update (#23), **When** the deploy workflow is reviewed, **Then** its sign-in step uses the same identity mechanism (no stored secret added) and no other deploy behaviour changes.

---

### User Story 2 - Make the failing updates pass (Priority: P2)

For each of the four failing updates (#9, #10, #8, #7), the maintainer gets the update plus the smallest companion changes it needs (matching peer tools, configuration or code adjustments) so the web check passes.

**Why this priority**: This is the work Dependabot could not do; it carries most of the value of staying current and most of the risk.

**Independent Test**: Apply one failing update with its companion changes on a branch; the web check (lint, type check, unit tests, build) passes and the app behaves as before.

**Acceptance Scenarios**:

1. **Given** a failing update and its companion changes, **When** the web check runs, **Then** lint, type checking, unit tests and the production build all pass.
2. **Given** an update needs a matching peer tool upgraded (for example the linter core alongside its rule set), **When** the change is made, **Then** the peer is upgraded in the same change and the reason is recorded.
3. **Given** an update would need a migration well beyond its own tooling (see FR-006), **When** that is found, **Then** the update is deferred, not forced, and the reason and blocking change are recorded.

---

### User Story 3 - Close out the Dependabot PRs (Priority: P3)

Once the consolidated change merges, each superseded Dependabot PR is closed with a short note pointing at the change that replaced it; any deferred update keeps a note on what blocks it.

**Why this priority**: Housekeeping; it only matters after Stories 1 and 2 land.

**Independent Test**: After merge, the open-PR list shows no Dependabot PR whose update is already on `main`.

**Acceptance Scenarios**:

1. **Given** the consolidated change is merged, **When** the open PRs are listed, **Then** no Dependabot PR for an applied update remains open.
2. **Given** an update was deferred, **When** its Dependabot PR is viewed, **Then** it carries a note saying why and what would unblock it.

### Edge Cases

- Dependabot rebases a PR during the work and its target version moves (some branch names already differ from their titles): the version applied is the one in the PR at the time of the change, and it is recorded.
- Two updates touch the same lock file: they are resolved together so the lock file reflects all applied updates at once.
- An update passes checks but changes visible behaviour (for example a translation falls back to its key): treated as a failure.
- An update raises the minimum runtime version beyond what the project declares: the declared minimum is raised in the same change, or the update is deferred if the hosting platform cannot meet it.
- A new Dependabot PR opens during the work: out of scope; noted, not added.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The change MUST apply every update in the Context table, except those deferred under FR-006.
- **FR-002**: All applied updates MUST land as one consolidated change on its own branch, reviewed through the project's pull request template (data, security, cost, contract impact).
- **FR-003**: Every check that passes on `main` before the change MUST pass after it.
- **FR-004**: Companion changes MUST be limited to what an update needs to pass: matching peer packages, configuration and small code adjustments. No unrelated upgrades or refactors.
- **FR-005**: User-visible behaviour of the web app MUST be unchanged: Spanish-only text, EUR and Spanish date/number formats, same screens and flows.
- **FR-006**: An update MUST be deferred, not forced, when passing it would need a migration outside its own tool chain (for example a new major version of the UI framework, or rewriting the build configuration wholesale). Each deferral MUST record the blocking change.
- **FR-007**: CI and deploy workflow updates MUST keep the same permissions and identity model; no new secrets, tokens or stored credentials.
- **FR-008**: No change may touch Siweb access rules, service schemas or shared contracts; if one appears needed, the update is deferred under FR-006.
- **FR-009**: The final pull request MUST list, per Dependabot PR, whether it was applied (with version) or deferred (with reason).
- **FR-010**: Superseded Dependabot PRs MUST be closed only after the consolidated change is merged, each with a note linking to it.

### Key Entities

- **Dependency update**: one Dependabot PR; has a package or action, from-version, to-version, area, check status and an outcome (applied; superseded, when a newer version applied for another update includes it; or deferred, with reason).
- **Companion change**: an edit an update needs to pass; always tied to exactly one update.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The 4 already-passing updates are on `main`, as applied or superseded by a newer version; each of the other 4 is applied or deferred with a written reason (8 of 8 accounted for).
- **SC-002**: 100% of checks that pass on `main` before the change pass after it.
- **SC-003**: 0 user-visible regressions: every screen covered by existing tests renders the same Spanish text and formats.
- **SC-004**: After merge, 0 open Dependabot PRs remain for updates already on `main`.
- **SC-005**: The maintainer reviews the whole change in one pull request with a per-PR outcome list, instead of eight.

## Assumptions

- The eight PRs in the Context table are the full scope; later Dependabot PRs are excluded.
- "Implement their fixes" means applying each version bump plus whatever it needs to pass, not only merging the green ones.
- One consolidated pull request is preferred over eight separate merges, so lock-file conflicts are solved once.
- The `web` check covers lint, type check, unit tests and build; passing it plus the existing suite is enough evidence for tooling updates.
- The TypeScript 7 and build-plugin majors may need matching upgrades of their peer tools; those count as companion changes when they stay within the web build tool chain (FR-004), otherwise FR-006 applies.
- Spec numbering skips 019 because `019-data-quality-sku` already exists in another open worktree.

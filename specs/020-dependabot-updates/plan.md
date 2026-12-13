# Implementation Plan: Apply open Dependabot updates

**Branch**: `020-dependabot-updates` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/020-dependabot-updates/spec.md`

## Summary

Apply the eight open Dependabot updates in one PR. The four failing ones (#7–#10) fail only at `npm ci` on peer-version conflicts, so the fix is to move each with its peers: eslint 10 with `@eslint/js` 10, Vite 8 and Vitest 4 with plugin-react 6, i18next 27 and Node 22 with react-i18next 18. TypeScript 7 (#7) is deferred: no `typescript-eslint` release accepts it yet. #11 (i18next 26) is superseded by i18next 27. Details in [research.md](research.md).

## Technical Context

**Language/Version**: TypeScript 5.x (unchanged), Node 20 → 22 for CI and the web build image; Python services untouched
**Primary Dependencies**: React 18 (unchanged), Vite 5 → 8, Vitest 2 → 4, @vitejs/plugin-react 4 → 6, eslint 9 → 10, @eslint/js 9 → 10, typescript-eslint → ^8.75, eslint-plugin-react-hooks 5 → 7, i18next 23 → 27, react-i18next 15 → 18; GitHub Actions upload-artifact 7, azure/login 3, setup-uv 10.4.2
**Storage**: N/A
**Testing**: `npm run lint`, `typecheck`, `test` (Vitest + jsdom), `build`, `check:bundle`; existing Python suites and `python -m gates run` must stay green
**Target Platform**: GitHub Actions (ubuntu), web build image `node:22-alpine` (served by nginx)
**Project Type**: web application (SPA in `apps/web`) inside a monorepo
**Performance Goals**: bundle stays within `bundleBudgetKb`; `charts` chunk preserved
**Constraints**: no user-visible change (es-ES only, EUR, Spanish dates); no contract, schema or Siweb allowlist change; no new secrets
**Scale/Scope**: 8 Dependabot PRs; ~4 workflow/Docker files, `apps/web/package.json`, lock file, `vite.config.ts`, possibly `eslint.config.js` and small i18n call-site fixes

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle / constraint | Effect of this change | Result |
|---|---|---|
| I. Least-privilege integrations (Siweb allowlist, two writes) | No connector or writer code touched | Pass |
| II. Privacy and synthetic data | No data or fixtures added; logs read only from public CI | Pass |
| III. Human-controlled purchasing | No purchasing logic touched | Pass |
| IV. Contract-first boundaries | No `packages/contracts` or schema change; gates run anyway | Pass |
| V. Tested, observable, cost-bounded | Existing suites are the regression test; no new Azure resources; CI minutes unchanged | Pass |
| No secrets (rule 2) / deploy identity (FR-007) | `azure/login` 3 keeps OIDC inputs; `permissions:` untouched | Pass |
| es-ES UI only (rule 8) | i18n major upgrades verified by screen tests; no new strings | Pass, verified in quickstart §2 |

Post-design re-check: unchanged, all pass. No Complexity Tracking entries.

## Project Structure

### Documentation (this feature)

```text
specs/020-dependabot-updates/
├── plan.md
├── research.md
├── data-model.md      # per-PR outcome record
├── quickstart.md
├── checklists/requirements.md
└── tasks.md           # /speckit-tasks
```

No `contracts/`: the change exposes no new interface.

### Source Code (repository root)

```text
.github/workflows/
├── ci.yml                 # upload-artifact 7, setup-uv 10.4.2, node 22
├── integration-gates.yml  # upload-artifact 7, setup-uv 10.4.2, node 22
└── deploy.yml             # azure/login 3
apps/web/
├── Dockerfile             # node:22-alpine build stage (re-pinned digest)
├── package.json           # versions + engines.node >=22
├── package-lock.json      # regenerated once
├── vite.config.ts         # Vite 8 chunk setting for "charts"
├── eslint.config.js       # only if eslint 10 needs it
└── src/**                 # only small i18n API fixes, if tests show any
```

**Structure Decision**: existing monorepo layout; no new files outside `specs/`.

## Delivery order (one branch, one commit per group)

1. **Actions** (#4, #23, #34): bump `uses:` lines; diff `deploy.yml` login inputs and `permissions:`.
2. **Node 22**: CI `node-version`, Dockerfile build stage, `engines.node`. Needed by eslint 10 (≥20.19), Vite 8 (≥20.19) and i18n (≥22).
3. **Lint** (#10): eslint 10, `@eslint/js` 10, typescript-eslint ^8.75, react-hooks 7; run `npm run lint`.
4. **Build** (#8): vite 8, plugin-react 6, vitest 4; port the `charts` chunk setting; run test, build, `check:bundle`.
5. **i18n** (#9, supersedes #11): i18next 27, react-i18next 18; run tests; fix small API breaks, else fall back to #11 alone (R2).
6. **Defer #7**: no version change; record the reason in the PR body.
7. With the lock file updated per group, run [quickstart.md](quickstart.md), run `python -m gates run`, open the PR with the outcome table from [data-model.md](data-model.md).
8. After merge: close #4, #8, #9, #10, #11, #23, #34 with a link; comment on #7.

## Risks

- **Vite 8 / Rolldown chunking**: object-form `manualChunks` may not carry over; the bundle check catches a lost `charts` chunk.
- **i18n majors**: four majors of i18next in one jump; screen tests are the guard, with #11-only as a fallback.
- **Node 22 image digest**: pin a new `node:22-alpine` digest by hand. Dependabot does not watch `apps/web/Dockerfile`: its docker entry uses `directory: "/"`, and there is no Dockerfile at the root. Fixing that is a follow-up outside this feature (FR-004).
- Dependabot may rebase PRs during the work; the applied versions are recorded in the PR body.

# Tasks: Apply open Dependabot updates

**Input**: Design documents from `specs/020-dependabot-updates/`
**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [quickstart.md](quickstart.md)

**Tests**: No new tests. The spec asks for no new behaviour; the existing suites (web lint, typecheck, unit tests, build, bundle check, Python suites, `python -m gates run`) are the regression check (FR-003, FR-005).

**Organization**: one phase per user story. Workflow actions are SHA-pinned (`uses: owner/action@<sha> # vX`): take the new SHA and comment from each Dependabot PR's diff (`gh pr diff <n>`), never from a tag lookup.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1, US2, US3 from spec.md

## Path Conventions

Monorepo; web app in `apps/web/`, workflows in `.github/workflows/`. All paths from the repo root.

---

## Phase 1: Setup

- [X] T001 Create branch `020-dependabot-updates` from up-to-date `main`; record the current version in each open Dependabot PR (`gh pr list --author app/dependabot --state open --json number,title`) in the outcome table of specs/020-dependabot-updates/data-model.md, since Dependabot may have rebased since 2026-12-10
- [X] T002 Baseline: run `npm ci && npm run lint && npm run typecheck && npm test && npm run build && npm run check:bundle` in apps/web and note the current size of the `charts` chunk in specs/020-dependabot-updates/research.md (R3) for comparison

---

## Phase 2: Foundational (Node 22)

**Purpose**: eslint 10 and Vite 8 need Node ≥20.19, i18next 27 and react-i18next 18 need Node ≥22 (research R1–R3). Blocks US2 only; US1 does not need it.

- [X] T003 [P] Change `node-version: 20` to `node-version: 22` in .github/workflows/ci.yml (line ~197) and .github/workflows/integration-gates.yml (line ~31)
- [X] T004 [P] Change the build stage `FROM node:20-alpine@sha256:…` to `node:22-alpine` pinned to its current digest (`docker buildx imagetools inspect node:22-alpine`, use the index digest) in apps/web/Dockerfile
- [X] T005 [P] Set `"engines": { "node": ">=22" }` in apps/web/package.json
- [X] T005a Run the T002 commands on Node 22; commit `build: Node 22 for CI and the web build image`

**Checkpoint**: `npm ci` and the baseline commands of T002 still pass on Node 22.

---

## Phase 3: User Story 1 - Land the updates that already pass (Priority: P1) 🎯 MVP

**Goal**: #4, #23, #34 and #11 on the branch, all checks green.

**Independent Test**: quickstart §1, §3 and §4 pass; the deploy workflow diff shows only `uses:` lines changed.

- [ ] T006 [P] [US1] #4: replace both `actions/upload-artifact@ea165f8… # v4` lines with the SHA and `# v7.0.2` comment from PR #4 in .github/workflows/ci.yml (line ~244) and .github/workflows/integration-gates.yml (line ~47)
- [ ] T007 [US1] #34: replace every `astral-sh/setup-uv@68559e9… # v10.3.3` line with the SHA and version comment from PR #34 in .github/workflows/ci.yml (6 places) and .github/workflows/integration-gates.yml (2 places)
- [ ] T008 [P] [US1] #23: replace both `azure/login@7184910… # v2` lines with the SHA and `# v3.1.0` comment from PR #23 in .github/workflows/deploy.yml (lines ~86, ~133); keep the `with:` inputs (client-id, tenant-id, subscription-id via OIDC) and the `permissions:` block unchanged (FR-007)
- [ ] T009 [US1] #11: set `"i18next": "^26.6.0"` in apps/web/package.json and run `npm install` in apps/web to update apps/web/package-lock.json
- [ ] T010 [US1] Run quickstart §1 in apps/web; if a translation-related test fails, fix the call site in apps/web/src/ only if the fix is small, else drop T009 and mark #11 deferred in specs/020-dependabot-updates/data-model.md
- [ ] T011 [US1] Verify FR-007 with `git diff main -- .github/workflows`: only `uses:` lines differ, plus `node-version: 22` if T005a is done
- [ ] T012 [US1] Commit: `chore(deps): apply Dependabot #4, #23, #34, #11`

**Checkpoint**: MVP. Push the branch and check CI; the PR opens at T027 with all groups (FR-002). If Story 2 stalls, the branch can still be opened with Story 1 alone.

---

## Phase 4: User Story 2 - Make the failing updates pass (Priority: P2)

**Goal**: #10, #8, #9 applied with their companions; #7 deferred with its reason.

**Independent Test**: quickstart §1 and §2 pass after each group; `npm ci` shows no ERESOLVE.

### Lint group (#10)

- [ ] T013 [US2] In apps/web/package.json set `eslint ^10.0.0`, `@eslint/js ^10.0.1`, `typescript-eslint ^8.75.0`, `eslint-plugin-react-hooks ^7.1.0`; run `npm install` to update apps/web/package-lock.json
- [ ] T014 [US2] Run `npm run lint` in apps/web; fix apps/web/eslint.config.js only if eslint 10 rejects it (keep the existing ignores and per-folder globals) and fix any new lint findings in apps/web/src/ without disabling rules
- [ ] T015 [US2] Run quickstart §1; commit `chore(deps): eslint 10 (Dependabot #10)`

### Build group (#8)

- [ ] T016 [US2] In apps/web/package.json set `vite ^8.0.0`, `@vitejs/plugin-react ^6.1.2`, `vitest ^4.0.0`; run `npm install` to update apps/web/package-lock.json
- [ ] T017 [US2] In apps/web/vite.config.ts replace `build.rollupOptions.output.manualChunks: { charts: ["recharts"] }` with `build.rolldownOptions.output.codeSplitting.groups: [{ name: "charts", test: /node_modules[\\/]recharts/ }]` (research R3); keep `chunkSizeWarningLimit`, the dev proxy and the `test` block
- [ ] T018 [US2] Run `npm test`; fix test setup in apps/web/vite.config.ts or apps/web/tests/unit/ only for Vitest 4 API changes (no assertion changes)
- [ ] T019 [US2] Run `npm run build && npm run check:bundle`; compare the `charts` chunk with the T002 baseline; commit `chore(deps): Vite 8, plugin-react 6, Vitest 4 (Dependabot #8)`

### i18n group (#9, supersedes #11)

- [ ] T020 [US2] In apps/web/package.json set `i18next ^27.0.1` and `react-i18next ^18.0.1`; run `npm install` to update apps/web/package-lock.json
- [ ] T021 [US2] Run `npm run typecheck && npm test`; fix small API breaks in the i18n setup and call sites under apps/web/src/ (no text or key changes); if the fixes go beyond small call-site edits, revert T020 to the last green i18next version and mark #9 deferred with the reason in specs/020-dependabot-updates/data-model.md
- [ ] T022 [US2] Quickstart §2: `npm run dev`, open the dashboard, proposals and suppliers screens, confirm Spanish text, `€` amounts and `dd/mm/aaaa` dates, no raw keys; commit `chore(deps): i18next 27, react-i18next 18 (Dependabot #9)`

### Deferral (#7)

- [ ] T023 [US2] Confirm #7 is still blocked: `npm view typescript-eslint@latest peerDependencies.typescript`; if the range still excludes 7, leave `typescript` unchanged and record the reason in specs/020-dependabot-updates/data-model.md; if it now includes 7, stop and ask the maintainer before taking it on

**Checkpoint**: every group passes quickstart §1; outcome table complete for all 8 PRs.

---

## Phase 5: User Story 3 - Close out the Dependabot PRs (Priority: P3)

**Goal**: no Dependabot PR left open for an update already on `main`.

**Independent Test**: `gh pr list --author app/dependabot --state open` lists only deferred PRs.

- [ ] T024 [US3] After the consolidated PR is merged (and only with the maintainer's OK), close each applied or superseded Dependabot PR with `gh pr close <n> --comment "Applied in <PR link>"`
- [ ] T025 [US3] Comment on each deferred PR (at least #7) with the reason and unblock condition from specs/020-dependabot-updates/data-model.md

---

## Phase 6: Polish & Cross-Cutting

- [ ] T026 Run `python -m gates run` from scripts/ and the Python suites per CI to confirm no side effect (quickstart §4)
- [ ] T027 Push the branch and open one PR using .github/pull_request_template.md; paste the outcome table from specs/020-dependabot-updates/data-model.md (FR-009) and list any Dependabot PR opened during the work as out of scope; data/security/cost/contract impact: none, Node 22 build image noted
- [ ] T028 Confirm every check that passes on `main` passes on the PR (SC-002), including `web`

---

## Dependencies & Execution Order

### Phase Dependencies

- Setup (T001–T002) → everything.
- Foundational (T003–T005a) → US2 only. US1 can start right after Setup; if Foundational runs first, its commit stays separate from T012.
- US1 → US2: US2 edits the same apps/web/package.json and lock file, so it starts after T012.
- US2 → Polish (T026–T028) → merge → US3.

### User Story Dependencies

- US1: independent (MVP).
- US2: after Foundational and US1 (shared manifest and lock file).
- US3: after the PR is merged.

### Within Each User Story

- US1: T006–T008 in any order, then T009 → T010 → T011 → T012.
- US2: groups in order lint → build → i18n → deferral; each group commits before the next starts (one lock file).

### Parallel Opportunities

- T003, T004, T005 (different files).
- T006, T007, T008 (T006 and T007 both touch ci.yml and integration-gates.yml on different lines; do them in one edit pass if working alone).
- T024 and T025.

## Parallel Example: User Story 1

```text
T006 upload-artifact pins  ┐
T007 setup-uv pins         ├─ then T009 i18next 26 → T010 → T011 → T012
T008 azure/login pins      ┘
```

## Implementation Strategy

### MVP First (User Story 1 Only)

Setup → US1 → push and check CI: four updates with zero companion work, shippable on their own if Story 2 stalls.

### Incremental Delivery

Then Foundational → lint group → build group → i18n group, one commit each, re-running quickstart §1 after each. Any group that fails its fallback rule is reverted and marked deferred without blocking the others.

### Parallel Team Strategy

Not useful: every web group edits the same lock file. One person, in order.

## Notes

- Never use `npm install --force` or `--legacy-peer-deps`; a peer conflict means a missing companion or a deferral.
- No fixtures, no real data, no Siweb host (AGENTS.md rules 1, 7a).
- Mark tasks `[X]` as they finish.

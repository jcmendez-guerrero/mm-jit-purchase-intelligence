# Research: Apply open Dependabot updates

Sources: the failing `web` job logs of #7–#10 (2026-12-10) and `npm view <pkg> peerDependencies engines` on the public registry. All four failures are `npm ci` peer-dependency conflicts (ERESOLVE); none reached lint, type check or tests.

## R1 — #10 @eslint/js 10: upgrade the linter core with it

- **Finding**: `@eslint/js@10.0.1` needs `eslint ^10`; the repo has `eslint ^9.10`. `typescript-eslint@8.75` accepts `eslint ^10`. `eslint-plugin-react-hooks@5` only accepts up to `^9`; 7.x accepts `^10`. The plugin is installed but not used in `eslint.config.js`.
- **Decision**: `eslint ^10`, `@eslint/js ^10`, `typescript-eslint ^8.75`, `eslint-plugin-react-hooks ^7` (keeps the package, unblocks the peer range). eslint 10 needs Node `^20.19 || ^22.13 || >=24`, which Node 22 (R2) meets.
- **Alternatives**: remove the unused react-hooks plugin (smaller, but drops a dependency someone added on purpose; left for the maintainer).

## R2 — #9 react-i18next 18 / #11 i18next: go to i18next 27 and Node 22

- **Finding**: `react-i18next@18.0.1` needs `i18next >=27.0.1`, so #11's 26.6.0 cannot coexist with #9. Both i18next 27 and react-i18next 18 declare `engines.node >=22`. CI (`ci.yml`, `integration-gates.yml`) and the web build image (`apps/web/Dockerfile`, `node:20-alpine`) use Node 20, which reached end of life on 2026-04-30.
- **Decision**: i18next `^27` (supersedes #11), react-i18next `^18`, Node 22 in both workflows and the Dockerfile build stage (new digest pin), `engines.node >=22`. The served image is nginx, so Node only affects the build stage.
- **Risk**: i18next 24–27 and react-i18next 16–18 carry breaking changes (init options, `t` typing). The unit suite and the es-ES rendering tests are the check; a failure caused by an API change is fixed in place if small, otherwise #9 is deferred and #11 lands alone at 26.6.0.
- **Alternatives**: apply #11 only and defer #9 (keeps Node 20, but stays on an unsupported Node line).

## R3 — #8 @vitejs/plugin-react 6: needs Vite 8 and Vitest 4

- **Finding**: plugin-react 6.1.2 needs `vite ^8`; the repo has `vite ^5.4`. `vitest ^2` pins Vite 5; `vitest@4.1` accepts `vite ^6 || ^7 || ^8`. Vite 8 bundles with Rolldown and needs Node `^20.19 || >=22.12`.
- **Decision**: `vite ^8`, `@vitejs/plugin-react ^6`, `vitest ^4`. Vite 8 dropped the object form of `manualChunks` and deprecates `build.rollupOptions` in favour of `build.rolldownOptions` (vite.dev/guide/migration). Replacement: `build.rolldownOptions.output.codeSplitting.groups: [{ name: "charts", test: /node_modules[\\/]recharts/ }]` (rolldown.rs/reference/OutputOptions.codeSplitting). The `test` pattern may leave recharts' d3-* dependencies out of the chunk; compare its size with the T002 baseline and widen the pattern if they fall out. Confirm `jsdom` 25 still runs under Vitest 4 (its peer is `*`).
- **Alternatives**: stay on plugin-react 4 (defers #8; Vite 5 is out of support).

**Baseline (T002, Node 20, 2026-12-10)**: 69 test files / 888 tests pass; JS gzip total 298.9 kB (budget 350), `charts` chunk 154.5 kB gzip (budget 160).

**Result (T019)**: Vitest 4 needs `/// <reference types="vitest/config" />` in `vite.config.ts` for the `test` block to type-check. With `codeSplitting.groups`, the `charts` chunk keeps recharts with its d3 and lodash dependencies, but React now stays in the main chunk (Rollup's object `manualChunks` used to pull React into `charts`). Sizes: `charts` 105.6 kB gzip (was 154.5), total JS 287.5 kB (was 300.8); both budgets pass. npm 10.9 (bundled with Node 22) crashes in `install` when adding Vitest 4 (`Cannot read properties of null (reading 'edgesOut')`); the lock file was written with npm 11.21, and `npm ci` with npm 10.9 installs it without errors.

## R4 — #7 TypeScript 7: defer

- **Finding**: the newest `typescript-eslint` (8.75) accepts `typescript >=4.8.4 <6.1.0`, so TypeScript 7 cannot install alongside the linter. TypeScript 7 is also the native compiler rewrite, whose programmatic API differs.
- **Decision**: defer #7 under FR-006. Unblocked when `typescript-eslint` publishes a release whose peer range includes TypeScript 7. Leave `typescript ^5.6` (TS 6 is in range but nobody asked for it).
- **Alternatives**: drop type-aware linting or `--force` install: both weaken checks; rejected.

## R5 — CI and deploy actions (#4, #23, #34)

- **Finding**: all three pass every check. `azure/login` 3 keeps OIDC federated sign-in; `upload-artifact` 7 and `setup-uv` 10.4.2 are drop-in for the inputs used.
- **Decision**: apply as is; check that the `deploy.yml` login step inputs and `permissions:` block are unchanged (FR-007).

## R6 — Delivery

- **Decision**: one branch, one PR; commits grouped per update so a single group can be reverted or dropped. Order: actions → eslint → Vite → i18n (riskiest last). Close superseded Dependabot PRs only after merge, with a comment; comment on #7 with the deferral reason.

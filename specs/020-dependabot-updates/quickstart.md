# Quickstart: validate the Dependabot updates

Run from the repo root on the feature branch. Needs Node 22 and `uv`. No network beyond the npm registry; no Siweb host.

## 1. Web app (covers #8, #9, #10, #11)

```bash
cd apps/web && npm ci
npm run lint
npm run typecheck
npm test
npm run build && npm run check:bundle
```

Expected: `npm ci` installs with no ERESOLVE; all four commands exit 0; the `charts` chunk still exists and stays within `bundleBudgetKb`.

## 2. Spanish rendering (FR-005)

`npm test` includes the screen tests; none may show a raw translation key. Spot check: `npm run dev`, open any screen, confirm Spanish text, `€` amounts and `dd/mm/aaaa` dates.

## 3. Workflows (covers #4, #23, #34)

```bash
git diff main -- .github/workflows
```

Expected: only `uses:` version lines and `node-version: 22` change; `permissions:` blocks and the `azure/login` inputs are identical.

## 4. Gates

```bash
cd scripts && python -m gates run
```

Expected: pass (no contract or schema change).

## 5. CI on the PR

All checks that pass on `main` pass on the PR, including `web`.

import { test, type Page } from "@playwright/test";
import { json } from "./dashboard-mock";
import { ROUTES, signInAs } from "./ui-helpers";

/** Feature 021 (T049): every side-menu screen in both themes at 1280 and 768 px, plus a refusal and a failed load. Synthetic data only. Run with CAPTURE_EVIDENCE=1. */

const OUT = "../../specs/021-fix-access-errors-ui-polish/evidence";
test.skip(!process.env.CAPTURE_EVIDENCE, "set CAPTURE_EVIDENCE=1 to refresh the screenshots");

async function mockLoaded(page: Page) {
  await page.route("**/api/policy-console", (r) => r.fulfill(json({
    purchasing: { ok: true, data: { as_of: "2026-11-09", weekly_budget: "400.00", policies: [] } },
    demand: { ok: true, data: { exclusions: [], rules: [] } },
    forecast: { ok: true, data: { as_of: "2026-11-09", parameters: [] } },
  })));
  await page.route("**/api/costs", (r) => r.fulfill(json([])));
  await page.route("**/api/cost-writes", (r) => r.fulfill(json([])));
  await page.route("**/api/proposals", (r) => r.fulfill(json([])));
  await page.route("**/api/suppliers", (r) => r.fulfill(json([{ id: "s1", name: "Proveedor Sintético A", terms: null, version: 1 }])));
  await page.route("**/api/scenarios", (r) => r.fulfill(json({ scenarios: [] })));
  await page.route("**/api/imports", (r) => r.fulfill(json({ datasets: [] })));
  await page.route("**/api/imports/jobs", (r) => r.fulfill(json({ jobs: [], background_over_rows: 0 })));
}

const slug = (path: string) => path.replace(/^\//, "");

for (const appearance of ["light", "dark"] as const) {
  for (const width of [1280, 768]) {
    for (const path of ROUTES) {
      test(`${path} ${appearance} ${width}`, async ({ page }) => {
        await page.addInitScript((a) => localStorage.setItem("mmi.ui.appearance", a), appearance);
        await page.setViewportSize({ width, height: 900 });
        await signInAs(page, "admin");
        await mockLoaded(page);
        await page.goto(path);
        await page.getByRole("heading", { level: 1 }).waitFor();
        await page.waitForTimeout(500);
        await page.screenshot({ path: `${OUT}/${slug(path)}-${appearance}-${width}.png`, fullPage: true });
      });
    }
  }
}

test("a refused screen shows only the no-access view", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await signInAs(page, "admin");
  await page.route("**/api/policy-console", (r) => r.fulfill(json({ detail: "auth_forbidden_role" }, 403)));
  await page.goto("/configuracion");
  await page.getByRole("link", { name: "Ir al panel de control" }).waitFor();
  await page.screenshot({ path: `${OUT}/refused-configuracion-light-1280.png`, fullPage: true });
});

test("a failed screen load shows one error and no placeholder", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await signInAs(page, "admin");
  await page.route("**/api/policy-console", (r) => r.fulfill(json({ detail: "internal_error" }, 500)));
  await page.goto("/configuracion");
  await page.getByRole("button", { name: "Reintentar" }).waitFor();
  await page.screenshot({ path: `${OUT}/error-configuracion-light-1280.png`, fullPage: true });
});

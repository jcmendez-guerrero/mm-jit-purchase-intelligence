import { expect, test, type Locator, type Page } from "@playwright/test";

/**
 * Feature 023, T088 (SC-004, SC-005): the lists and charts with 10,000 products, 1,096 days and 50,000 audit entries, on the real stack.
 * Start and fill the stack as scripts/live-stack/README.md says, with `seed.py --large` and `--bff-database-url`, then:
 *   PLAYWRIGHT_BASE_URL=http://localhost:8080 npx playwright test --config playwright.live.config.ts tests/live/large-data.spec.ts
 * Suppliers, costs and proposals are not in the large dataset: their service tests measure 10,000 rows (tests/test_paging_scale.py).
 * Without the large dataset every test is skipped with that reason.
 */

const FIRST_ROWS_MS = 2000;
const CHANGE_MS = 1000;
const ROUNDS = 5;

async function signInAs(page: Page, userId: "buyer-1" | "admin-1") {
  const res = await page.request.post("/api/auth/dev-login", { data: { user_id: userId, roles: [] } });
  expect(res.ok(), `dev login as ${userId}: ${res.status()}`).toBeTruthy();
}

async function timed(what: () => Promise<unknown>): Promise<number> {
  const t0 = performance.now();
  await what();
  return Math.round(performance.now() - t0);
}

const p95 = (values: number[]) => [...values].sort((a, b) => a - b)[Math.ceil(values.length * 0.95) - 1]!;

/** Runs a change of a list and waits until its answer is on the screen. */
const change = (page: Page, path: string, act: () => Promise<unknown>, block: Locator, shows: RegExp) =>
  timed(async () => {
    const [answer] = await Promise.all([page.waitForResponse((r) => r.url().includes(path)), act()]);
    expect(answer.ok(), `${answer.status()} ${answer.url()}`).toBeTruthy();
    await expect(page.locator('.mmi-table-region[aria-busy="true"]')).toHaveCount(0);
    await expect(block.getByText(shows)).toBeVisible();
  });

test.beforeEach(async ({ page }) => {
  await signInAs(page, "admin-1");
  const res = await page.request.get("/api/dashboard/risk/page?page=1");
  const total = res.ok() ? ((await res.json()) as { page_info: { total_all: number } }).page_info.total_all : 0;
  test.skip(total < 1000, "the large synthetic dataset is not loaded: run scripts/live-stack/seed.py --large (scripts/live-stack/README.md)");
});

const LISTS = [
  { name: "alertas", open: "/panel", table: "Tabla de riesgos detectados", path: "/dashboard/risk/page", search: true, sort: "Disponible" },
  { name: "detalle", open: "/panel?detalle=inventory_value", table: "Productos que forman el valor del inventario", path: "/dashboard/drilldown", search: true, sort: "SKU" },
  { name: "registro", open: "/administracion/registro", table: null, path: "/admin/audit", search: false, sort: null },
];

for (const list of LISTS) {
  test(`${list.name}: first rows, and each search, sort and page change, in time`, async ({ page }) => {
    const table = list.table ? page.getByRole("table", { name: list.table }) : page.getByRole("tabpanel").getByRole("table");
    const first = await timed(async () => {
      await page.goto(list.open);
      await expect(table.locator("tbody tr").first()).toBeVisible();
    });
    const block = table.locator("xpath=ancestor::*[contains(@class, \"mmi-table-block\")]");
    const times: number[] = [];
    for (let i = 0; i < ROUNDS; i++) {
      times.push(await change(page, list.path, () => block.getByRole("button", { name: "Siguiente" }).click(), block, /^Página 2 de/));
      times.push(await change(page, list.path, () => block.getByRole("button", { name: "Última" }).click(), block, /^Página (\S+) de \1$/));
      if (list.sort) times.push(await change(page, list.path, () => table.getByRole("button", { name: list.sort! }).click(), block, /^Página 1 de/));
      else times.push(await change(page, list.path, () => block.getByRole("button", { name: "Primera" }).click(), block, /^Página 1 de/));
      if (list.search) {
        times.push(await change(page, list.path, () => block.getByRole("searchbox").fill(`SYN-00${i}`), block, / de 1?\d\.\d{3}$/));      // includes the 300 ms wait after the last key
        times.push(await change(page, list.path, () => block.getByRole("searchbox").fill(""), block, /^Página 1 de/));
      }
    }
    console.log(`${list.name}: first rows ${first} ms; ${times.length} changes, p95 ${p95(times)} ms, worst ${Math.max(...times)} ms`);
    expect(first).toBeLessThan(FIRST_ROWS_MS);
    expect(p95(times)).toBeLessThan(CHANGE_MS);
  });
}

test("three years of demand: the chart is readable and follows a period in time, for all products and for one", async ({ page }) => {
  const day = (back: number) => new Date(Date.now() - back * 86_400_000).toISOString().slice(0, 10);
  const alerts = (await (await page.request.get("/api/dashboard/risk/page?page=1")).json()) as { items: Array<{ sku: string }> };
  for (const path of [`/panel?desde=${day(1094)}&hasta=${day(0)}`, `/panel/skus/${alerts.items[0]!.sku}`]) {
    const chart = page.getByRole("figure", { name: "Demanda diaria real y previsión" });
    const shown = await timed(async () => {
      await page.goto(path);
      await expect(chart.locator(".recharts-line path").first()).toBeAttached();            // a product without sales draws a flat line, which has no height
    });
    const days = Number(await chart.getByRole("slider", { name: "Inicio del periodo" }).getAttribute("max"));
    expect(days).toBeGreaterThan(900);                       // the dataset ends on 2026-11-09, so its last days fall outside three years counted from today
    const followed = await timed(async () => {
      await chart.getByRole("slider", { name: "Inicio del periodo" }).fill(String(days - 40));
      await expect(chart).toContainText("Valores por día.");
    });
    console.log(`${path.split("?")[0]}: chart ${shown} ms, period ${followed} ms, ${days + 1} days`);
    expect(shown).toBeLessThan(FIRST_ROWS_MS);
    expect(followed).toBeLessThan(CHANGE_MS);
  }
});

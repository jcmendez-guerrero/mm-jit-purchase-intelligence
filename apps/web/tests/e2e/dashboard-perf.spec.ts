import { expect, test } from "@playwright/test";
import { json, overview, signIn } from "./dashboard-mock";

/**
 * T125 / T083: the screen shows its first meaningful content within 2 seconds (SC-005) for a payload of about
 * 1,000 variants, and the layout does not visibly shift when the data arrives. This measures the browser side; the
 * services are timed in their own suites.
 */

const BUDGET_MS = 2000;
const MAX_LAYOUT_SHIFT = 0.1; // the usual "good" threshold for cumulative layout shift

test("first meaningful content is visible within 2 seconds with 1,000 alerts, without layout shift", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json(overview(1000))));
  await page.addInitScript(() => {
    (window as unknown as { __cls: number }).__cls = 0;
    new PerformanceObserver((list) => {
      for (const e of list.getEntries() as unknown as Array<{ value: number; hadRecentInput: boolean }>) {
        if (!e.hadRecentInput) (window as unknown as { __cls: number }).__cls += e.value;
      }
    }).observe({ type: "layout-shift", buffered: true });
  });
  const t0 = Date.now();
  await page.goto("/");
  await expect(page.getByLabel("Valor del stock")).toContainText("1.234,50");
  await expect(page.getByRole("table", { name: "Tabla de riesgos detectados" })).toBeVisible();
  const elapsed = Date.now() - t0;
  await page.waitForTimeout(500); // let late shifts happen
  const cls = await page.evaluate(() => (window as unknown as { __cls: number }).__cls);
  console.log(`dashboard first meaningful content: ${elapsed} ms, cumulative layout shift ${cls.toFixed(3)}`);
  expect(elapsed).toBeLessThan(BUDGET_MS);
  expect(cls).toBeLessThan(MAX_LAYOUT_SHIFT);
});

test("when the data arrives after a delay the page does not jump (the skeleton has the final shape)", async ({ page }) => {
  await signIn(page);
  await page.route("**/api/dashboard/overview*", async (r) => {
    await new Promise((res) => setTimeout(res, 800));
    return r.fulfill(json(overview(3)));
  });
  await page.addInitScript(() => {
    (window as unknown as { __cls: number }).__cls = 0;
    new PerformanceObserver((list) => {
      for (const e of list.getEntries() as unknown as Array<{ value: number; hadRecentInput: boolean }>) {
        if (!e.hadRecentInput) (window as unknown as { __cls: number }).__cls += e.value;
      }
    }).observe({ type: "layout-shift", buffered: true });
  });
  await page.goto("/");
  await expect(page.getByRole("status", { name: "Cargando datos" })).toBeVisible();
  await expect(page.getByLabel("Valor del stock")).toBeVisible({ timeout: 5000 });
  await page.waitForTimeout(500);
  const cls = await page.evaluate(() => (window as unknown as { __cls: number }).__cls);
  console.log(`layout shift when data arrives after a delay: ${cls.toFixed(3)}`);
  expect(cls).toBeLessThan(MAX_LAYOUT_SHIFT);
});

/** Feature 014 (T062, SC-007): a filter change updates every figure, the charts included, within 2 seconds (browser side, services simulated with a 150 ms answer each). */
test("a filter change updates the cards and the charts within 2 seconds", async ({ page }) => {
  const { charts, freshness, indicators } = await import("./dashboard-mock");
  await signIn(page);
  const slow = async (fulfill: () => Promise<void>) => {
    await new Promise((r) => setTimeout(r, 150));
    await fulfill();
  };
  await page.route("**/api/dashboard/overview*", (r) => {
    const category = new URL(r.request().url()).searchParams.get("category");
    return slow(() => r.fulfill(json(overview(1000, { indicators: indicators().map((i) => (i.key === "stock_value" ? { ...i, value: category === "A" ? "555.00" : i.value } : i)) }))));
  });
  await page.route("**/api/dashboard/charts*", (r) => slow(() => r.fulfill(json(charts()))));
  await page.route("**/api/dashboard/freshness*", (r) => r.fulfill(json(freshness())));
  await page.goto("/");
  await expect(page.getByLabel("Valor del stock")).toContainText("1.234,50");
  const t0 = Date.now();
  await page.getByLabel("Categoría").selectOption("A");
  await expect(page.getByLabel("Valor del stock")).toContainText("555,00");
  await expect(page.getByRole("heading", { name: "Valor que caduca por tramo" })).toBeVisible();
  const elapsed = Date.now() - t0;
  console.log(`dashboard filter change, cards and charts: ${elapsed} ms`);
  expect(elapsed).toBeLessThan(BUDGET_MS);
});

/** Feature 023, T080 (SC-005): three years of days are readable within 2 seconds and follow a period within 1 second. */
test("a chart of three years is readable within 2 seconds and follows a new period within 1 second", async ({ page }) => {
  const DAY = 86_400_000;
  const series = Array.from({ length: 1095 }, (_, i) => ({ day: new Date(Date.now() - (1094 - i) * DAY).toISOString().slice(0, 10), actual: (i * 7) % 23, censored_rows: i % 97 === 0 ? 1 : 0, kind: "actual_erp" }));
  await signIn(page);
  await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json(overview(1, { trend: { ok: true, data: { from: series[0]!.day, to: series.at(-1)!.day, series, estimated: [] } } }))));
  const t0 = Date.now();
  await page.goto("/panel");
  const chart = page.getByRole("figure", { name: "Demanda diaria real y previsión" });
  await expect(chart.locator(".recharts-line path").first()).toBeVisible();
  const shown = Date.now() - t0;
  const slider = chart.getByRole("slider", { name: "Inicio del periodo" });
  const t1 = Date.now();
  await slider.fill("1050");
  await expect(chart).toContainText("Valores por día.");
  const followed = Date.now() - t1;
  console.log(`three years: chart ${shown} ms, period ${followed} ms`);
  expect(shown).toBeLessThan(BUDGET_MS);
  expect(followed).toBeLessThan(1000);
});

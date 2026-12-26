import { expect, test, type Page } from "@playwright/test";
import { charts, drillPage, json, overview, signIn } from "./dashboard-mock";

/** Feature 023, T073 (US5): exploring three years of history. Synthetic series; the services are simulated. */

const DAY = 86_400_000;
const iso = (ms: number) => new Date(ms).toISOString().slice(0, 10);
const TODAY = Date.parse(iso(Date.now()));
const DAYS = 1095;
/** Demand 5 every day, one day with 400, one stockout. */
const series = Array.from({ length: DAYS }, (_, i) => ({ day: iso(TODAY - (DAYS - 1 - i) * DAY), actual: i === 500 ? 400 : 5, censored_rows: i === DAYS - 3 ? 1 : 0, kind: "actual_erp" }));
const estimated = Array.from({ length: 28 }, (_, i) => ({ day: iso(TODAY + (i + 1) * DAY), mean: "3.50", upper: "6.00", kind: "forecast" }));
const trend = (over: Record<string, unknown> = {}) => ({ trend: { ok: true, data: { from: series[0]!.day, to: iso(TODAY), series, estimated, estimated_basis: { variants: 12, seed_assisted: 0, reason: null, upper_level: "0.95" }, ...over } } });

const open = async (page: Page, over = trend()) => {
  await signIn(page);
  await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json(overview(1, over))));
  await page.goto("/panel");
  return page.getByRole("figure", { name: "Demanda diaria real y previsión" });
};

test("three years are grouped by month, say so, and keep the highest day and the stockout", async ({ page }) => {
  const chart = await open(page);
  await expect(chart).toContainText("Media diaria por mes, con mínimo y máximo.");
  await expect(chart.locator(".recharts-reference-line")).toHaveCount(1);
  await expect(chart).toContainText("Hoy");
  await chart.getByRole("application").focus();
  let read = "";
  for (let i = 0; i < 38; i++) {
    await page.keyboard.press(i === 0 ? "Home" : "ArrowRight");
    read += `${await chart.locator(".mmi-chart-point").innerText()}\n`;
  }
  expect(read).toContain("máximo 400");
  expect(read).toContain("días con rotura de stock: 1");
  expect(read).toContain("previsión 3,5, hasta 6,0");
});

test("the period is chosen with the keyboard, read as dates, and undone with one action", async ({ page }) => {
  const chart = await open(page);
  const from = chart.getByRole("slider", { name: "Inicio del periodo" });
  await expect(from).toHaveAttribute("aria-valuetext", /^\d{2}\/\d{2}\/\d{4}$/);
  await from.focus();
  await page.keyboard.press("End");
  for (let i = 0; i < 6; i++) await page.keyboard.press("PageDown");
  for (let i = 0; i < 40; i++) await page.keyboard.press("ArrowRight");
  await expect(chart.getByRole("button", { name: "Ver todo" })).toBeEnabled();
  await chart.getByRole("button", { name: "Ver todo" }).click();
  await expect(from).toHaveValue("0");
  await expect(chart.getByRole("button", { name: "Ver todo" })).toBeDisabled();
});

test("the period is chosen with the mouse, and the table holds the exact days of that period", async ({ page }) => {
  const chart = await open(page);
  const from = chart.getByRole("slider", { name: "Inicio del periodo" });
  const box = (await from.boundingBox())!;
  await from.click({ position: { x: box.width * 0.96, y: box.height / 2 } });
  await expect(chart).toContainText("Valores por día.");
  const start = Number(await from.inputValue());
  await chart.getByRole("button", { name: "Ver como tabla" }).click();
  await expect(chart.locator("tbody tr")).toHaveCount(DAYS + 28 - start);
});

test.describe("on a touch screen", () => {
  test.use({ hasTouch: true, viewport: { width: 390, height: 844 } });
  test("the period follows a tap", async ({ page }) => {
    const chart = await open(page);
    const from = chart.getByRole("slider", { name: "Inicio del periodo" });
    await from.scrollIntoViewIfNeeded();
    const box = (await from.boundingBox())!;
    expect(box.height).toBeGreaterThanOrEqual(24);
    await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);
    await expect(chart.getByRole("button", { name: "Ver todo" })).toBeEnabled();
  });
});

test("the grouping and the visible series can be changed; days are offered only for a year or less", async ({ page }) => {
  const chart = await open(page);
  const grain = chart.getByLabel("Agrupar por");
  await expect(grain.locator("option", { hasText: "Días" })).toBeDisabled();
  await grain.selectOption("week");
  await expect(chart).toContainText("Media diaria por semana, con mínimo y máximo.");
  const forecast = chart.getByRole("button", { name: "Previsión (no son ventas reales)" });
  const lines = chart.locator(".recharts-line");
  await expect(lines).toHaveCount(2);
  await forecast.click();
  await expect(forecast).toHaveAttribute("aria-pressed", "false");
  await expect(lines).toHaveCount(1);
});

test("a day opens its products with the keyboard", async ({ page }) => {
  const chart = await open(page, trend({ series: series.slice(-30) }));
  const asked: string[] = [];
  await page.route("**/api/dashboard/drilldown*", (r) => {
    asked.push(new URL(r.request().url()).searchParams.get("day") ?? "");
    return r.fulfill(json(drillPage("trend_day", [])));
  });
  await chart.getByRole("application").focus();
  await page.keyboard.press("Home");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("complementary", { name: /Productos vendidos el/ })).toBeVisible();
  expect(asked[0]).toBe(series.at(-30)!.day);
});

test("the previous charts stay and are marked while new data arrives", async ({ page }) => {
  await open(page);
  const value = page.getByRole("figure", { name: "Evolución del inventario valorado" });
  await expect(value).toBeVisible();
  await page.route("**/api/dashboard/overview*", async (r) => { await new Promise((d) => setTimeout(d, 1500)); await r.fulfill(json(overview(1, trend()))); });
  await page.route("**/api/dashboard/charts*", async (r) => { await new Promise((d) => setTimeout(d, 1500)); await r.fulfill(json(charts())); });
  await page.getByLabel("Almacén").selectOption("2");
  await expect(value.getByRole("application")).toHaveAttribute("aria-busy", "true");
  await expect(page.getByRole("figure", { name: "Demanda diaria real y previsión" }).getByRole("application")).toHaveAttribute("aria-busy", "true");
  await expect(value.getByRole("application")).toHaveAttribute("aria-busy", "false");
});

test("no sales and no forecast are explained, and a viewer gets no value history", async ({ page }) => {
  await signIn(page, ["viewer"]);
  await page.route("**/api/dashboard/overview*", (r) => r.fulfill(json(overview(1, trend({ series: [], estimated: [], estimated_basis: { variants: 0, seed_assisted: 0, reason: "no_forecast", upper_level: "0.95" } })))));
  await page.goto("/panel");
  await expect(page.getByText(/No hay previsión disponible/)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Evolución del inventario valorado" })).toBeVisible();
  await expect(page.getByRole("figure", { name: "Evolución del inventario valorado" })).toHaveCount(0);
});

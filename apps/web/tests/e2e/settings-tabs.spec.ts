import { expect, test, type Page } from "@playwright/test";
import { json } from "./dashboard-mock";
import { expectNoHorizontalScroll, signInAs } from "./ui-helpers";

/** T034 (feature 023, US3): settings in tabs with their own address. Synthetic data. */

const sections = {
  purchasing: { ok: true, data: { as_of: "2026-11-09", weekly_budget: null, policies: [] } },
  demand: { ok: true, data: { exclusions: [], rules: [] } },
  forecast: { ok: true, data: { as_of: "2026-11-09", parameters: [{ key: "lead_time", value: "7", min: "1", max: "60", default: "7", kind: "int", revision: 1, in_force_revision: null }] } },
};

async function consoleMock(page: Page, failing: string[] = []) {
  const asked: string[] = [];
  await page.route("**/api/policy-console*", (r) => {
    const section = new URL(r.request().url()).searchParams.get("section") as keyof typeof sections;
    asked.push(section);
    return failing.includes(section) ? r.fulfill(json({ detail: "internal_error" }, 500)) : r.fulfill(json({ [section]: sections[section] }));
  });
  return asked;
}

const tab = (page: Page, name: string) => page.getByRole("tab", { name, exact: true });

test("a link opens its tab, and reload and back return to it; only the open tab asks for data", async ({ page }) => {
  await signInAs(page, "admin");
  const asked = await consoleMock(page);
  await page.goto("/configuracion/prevision");
  await expect(tab(page, "Parámetros de previsión")).toHaveAttribute("aria-selected", "true");
  await expect(page.locator("#par-lead_time")).toBeVisible();
  expect([...new Set(asked)]).toEqual(["forecast"]);
  await tab(page, "Demanda y criticidad").click();
  await expect(page).toHaveURL(/\/configuracion\/demanda$/);
  await page.reload();
  await expect(tab(page, "Demanda y criticidad")).toHaveAttribute("aria-selected", "true");
  await page.goBack();
  await expect(tab(page, "Parámetros de previsión")).toHaveAttribute("aria-selected", "true");
});

test("by keyboard: arrows move the focus, Enter opens, and the focus stays on the tab", async ({ page }) => {
  await signInAs(page, "admin");
  await consoleMock(page);
  await page.goto("/configuracion/compras");
  await tab(page, "Compras").focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  await expect(tab(page, "Demanda y criticidad")).toBeFocused();
  await expect(page).toHaveURL(/\/compras$/);
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/demanda$/);
  await expect(tab(page, "Demanda y criticidad")).toBeFocused();
});

test("changing tab with unsaved changes asks first: stay keeps them, leave discards them", async ({ page }) => {
  await signInAs(page, "buyer");
  await consoleMock(page);
  await page.goto("/configuracion/prevision");
  await page.locator("#par-lead_time").fill("9");
  await tab(page, "Compras").click();
  const dialog = page.getByRole("dialog", { name: "Tienes cambios sin guardar" });
  await dialog.getByRole("button", { name: "Seguir editando" }).click();
  await expect(page.locator("#par-lead_time")).toHaveValue("9");
  await expect(page).toHaveURL(/\/prevision$/);
  await tab(page, "Compras").click();
  await dialog.getByRole("button", { name: "Descartar cambios" }).click();
  await expect(page).toHaveURL(/\/compras$/);
});

test("one failing tab can be retried while the others work", async ({ page }) => {
  await signInAs(page, "buyer");
  const failing = ["demand"];
  await consoleMock(page, failing);
  await page.goto("/configuracion/demanda");
  await expect(page.getByRole("button", { name: "Reintentar" })).toBeVisible();
  await tab(page, "Parámetros de previsión").click();
  await expect(page.locator("#par-lead_time")).toBeVisible();
  await tab(page, "Demanda y criticidad").click();
  await expect(page.getByRole("button", { name: "Reintentar" })).toBeVisible();
  failing.length = 0;
  await page.getByRole("button", { name: "Reintentar" }).click();
  await expect(page.getByRole("button", { name: "Reintentar" })).toHaveCount(0);
});

test("the quick jump offers the tabs the role may open", async ({ page }) => {
  await signInAs(page, "buyer");
  await consoleMock(page);
  await page.goto("/panel");
  await page.getByRole("button", { name: "Buscar pantalla o producto" }).click();
  const search = page.getByPlaceholder("Escribe una pantalla, un SKU o el nombre de un producto");
  await search.fill("auditoría de reglas");
  await expect(page.getByRole("listbox").getByRole("option")).toHaveCount(0);
  await search.fill("demanda y");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/configuracion\/demanda$/);
});

for (const path of ["/configuracion/auditoria", "/administracion/registro"]) {
  test(`${path} at 375 px: the page does not scroll sideways and the open tab is in view`, async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await signInAs(page, "admin");
    await consoleMock(page);
    // the tabs get wider when Inter arrives: late, and after a narrower typeface
    await page.route("**/*.woff2", async (r) => { await new Promise((done) => setTimeout(done, 400)); await r.continue(); });
    await page.addInitScript(() => document.addEventListener("DOMContentLoaded", () => {
      document.head.insertAdjacentHTML("beforeend", '<style>@font-face { font-family: "Narrow"; src: local("Arial"), local("Liberation Sans"); size-adjust: 80%; }</style>');
      document.documentElement.style.setProperty("--mmi-font-text", '"Inter", "Narrow"');
    }));
    await page.goto(path);
    const open = page.getByRole("tab", { selected: true });
    await expect(open).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    await expect(open).toBeInViewport({ ratio: 0.9 });
    await expectNoHorizontalScroll(page);
  });
}

import { expect, test, type Page } from "@playwright/test";
import { expectNoHorizontalScroll, mockSuppliers, signInAs } from "./ui-helpers";

/** T028 (feature 023, US2) — the navigation panel collapses to icons without losing anything. Synthetic data. */

const collapse = (page: Page) => page.getByRole("button", { name: "Contraer menú" });
const expand = (page: Page) => page.getByRole("button", { name: "Expandir menú" });
const nav = (page: Page) => page.getByRole("navigation", { name: "Menú principal de navegación" });
const contentWidth = (page: Page) => page.locator(".mmi-main-col").evaluate((e) => e.getBoundingClientRect().width);

test.beforeEach(async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await signInAs(page, "admin");
});

test("collapsing frees at least 160 px at once and keeps filters, scroll and focus, with no new request", async ({ page }) => {
  await page.goto("/panel?almacen=2");
  await expect(page.getByLabel("Almacén")).toHaveValue("2");
  await page.waitForLoadState("networkidle");
  await expect(collapse(page)).toHaveAttribute("aria-expanded", "true");
  const before = await contentWidth(page);
  await page.evaluate(() => window.scrollTo(0, 300));
  const requests: string[] = [];
  page.on("request", (r) => r.url().includes("/api/") && requests.push(r.url()));
  const ms = await page.evaluate(async () => {
    const button = document.querySelector<HTMLElement>(".mmi-nav__toggle")!;
    const main = document.querySelector(".mmi-main-col")!;
    const width = main.getBoundingClientRect().width;
    button.focus();
    const start = performance.now();
    button.click();
    while (main.getBoundingClientRect().width === width && performance.now() - start < 2000) await new Promise(requestAnimationFrame);
    return performance.now() - start;
  });
  expect(ms).toBeLessThan(300);
  expect((await contentWidth(page)) - before).toBeGreaterThanOrEqual(160);
  await expect(expand(page)).toBeFocused();
  await expect(expand(page)).toHaveAttribute("aria-expanded", "false");
  expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(200);
  await expect(page).toHaveURL(/almacen=2/);
  expect(requests).toEqual([]);
  await expectNoHorizontalScroll(page);
});

test("the choice is applied before the first paint after a reload, on every screen", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("mmi.ui.nav", "collapsed"));
  await page.route("**/src/main.tsx*", (r) => r.abort());       // the app never starts: only the script in the head can have set the state
  await page.goto("/costes");
  expect(await page.evaluate(() => document.documentElement.dataset.nav)).toBe("collapsed");
  await page.unroute("**/src/main.tsx*");
  await page.goto("/costes");
  await expect(expand(page)).toBeVisible();
  await nav(page).getByRole("link", { name: "Escenarios", exact: true }).click();
  await expect(page).toHaveURL(/\/escenarios$/);
  await expect(expand(page)).toBeVisible();
});

test("collapsed: names on pointing and focus, closed with Escape; 44 px targets; the current screen is marked by a bar", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("mmi.ui.nav", "collapsed"));
  await page.goto("/panel");
  const link = nav(page).getByRole("link", { name: "Propuestas de compra", exact: true });
  const label = link.locator(".mmi-nav__label");
  const shown = () => label.evaluate((e) => e.getBoundingClientRect().width > 20);
  expect(await shown()).toBe(false);
  await link.hover();
  expect(await shown()).toBe(true);
  const [icon, name] = [await link.boundingBox(), await label.boundingBox()];
  expect(Math.abs(icon!.y + icon!.height / 2 - (name!.y + name!.height / 2))).toBeLessThan(icon!.height / 2);
  expect(name!.x).toBeGreaterThanOrEqual(60);
  await page.keyboard.press("Escape");
  await expect.poll(shown).toBe(false);
  await page.mouse.move(800, 500);
  await expand(page).focus();
  await page.keyboard.press("Shift+Tab");
  expect(await page.evaluate(() => document.activeElement!.querySelector(".mmi-nav__label")!.getBoundingClientRect().width)).toBeGreaterThan(20);
  for (const box of await nav(page).getByRole("link").evaluateAll((els) => els.map((e) => e.getBoundingClientRect().toJSON() as DOMRect))) {
    expect(box.width).toBeGreaterThanOrEqual(44);
    expect(box.height).toBeGreaterThanOrEqual(44);
  }
  const current = nav(page).locator('[aria-current="page"]');
  await expect(current).toHaveCount(1);
  expect(await current.evaluate((e) => getComputedStyle(e).boxShadow)).toContain("inset");
  await expect(page.locator(".mmi-rail__isotipo")).toBeVisible();
  await expect(page.locator(".mmi-rail .mmi-logo-plate")).toBeHidden();
});

test("both states offer the same destinations in the same order", async ({ page }) => {
  await page.goto("/panel");
  const names = () => nav(page).getByRole("link").allInnerTexts();
  await expect(nav(page).getByRole("link").first()).toBeVisible();
  const wide = await names();
  await collapse(page).click();
  expect(await nav(page).getByRole("link").evaluateAll((els) => els.map((e) => e.textContent))).toEqual(wide);
});

test("a page below a screen marks its destination", async ({ page }) => {
  await page.goto("/panel/skus/SYN-001");
  await expect(nav(page).getByRole("link", { name: "Panel de control", exact: true })).toHaveAttribute("aria-current", "page");
});

test("an entry that is not saved survives the change", async ({ page }) => {
  await signInAs(page, "buyer");
  await page.route("**/api/scenarios", (r) => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ scenarios: [] }) }));
  await mockSuppliers(page, []);
  await page.goto("/escenarios");
  const field = page.locator("#sc-name");
  await field.fill("Prueba sin guardar");
  await collapse(page).click();
  await expect(field).toHaveValue("Prueba sin guardar");
});

test("below 1024 px the drawer shows full names and neither reads nor changes the saved state", async ({ page }) => {
  await page.setViewportSize({ width: 768, height: 1024 });
  await page.addInitScript(() => localStorage.getItem("mmi.ui.nav") ?? localStorage.setItem("mmi.ui.nav", "collapsed"));
  await page.goto("/panel");
  const menu = page.getByRole("button", { name: "Abrir menú" });
  await menu.click();
  const drawer = page.getByRole("dialog", { name: "Menú de navegación" });
  expect(await drawer.getByRole("link", { name: "Propuestas de compra" }).locator(".mmi-nav__label").evaluate((e) => e.getBoundingClientRect().width)).toBeGreaterThan(60);
  await page.keyboard.press("Escape");
  await expect(drawer).toHaveCount(0);
  await expect(menu).toBeFocused();
  await menu.click();
  await page.mouse.click(740, 600);
  await expect(drawer).toHaveCount(0);
  expect(await page.evaluate(() => localStorage.getItem("mmi.ui.nav"))).toBe("collapsed");
});

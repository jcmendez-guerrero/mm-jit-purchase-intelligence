import { expect, test, type Page } from "@playwright/test";
import { json, overview, riskPage } from "./dashboard-mock";
import { signInAs } from "./ui-helpers";

test.describe("Accessibility labels and keyboard navigation (T119)", () => {
  test.beforeEach(async ({ page }) => {
    await page.route("**/api/me", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          user_id: "buyer-1",
          roles: ["viewer", "buyer"],
          mfa_auth_time: new Date().toISOString(),
          csrf_token: "mock-csrf-token",
        }),
      });
    });

    await page.route("**/api/dashboard/overview*", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(overview()) }));
    await page.route("**/api/dashboard/risk/page*", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(riskPage()) }));
  });

  test("main navigation and tables have proper aria labels and headings", async ({ page }) => {
    await page.goto("/");

    // Check accessible landmark and headings
    await expect(page.locator("nav[aria-label='Menú principal de navegación']")).toBeVisible();
    await expect(page.locator("h1").first()).toBeVisible();
    await expect(page.locator("h2#dashboard-title")).toBeVisible();

    // Check risk table accessibility label
    await expect(page.locator("table[aria-label='Tabla de riesgos detectados']")).toBeVisible();
  });

  test("supports keyboard tab navigation across menu tabs", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator("#contenido")).toBeAttached();

    // Tab through the navigation buttons
    await page.keyboard.press("Tab");
    // Ensure focus is on an interactive element
    const activeElement = await page.evaluate(() => document.activeElement?.tagName);
    expect(["BUTTON", "A", "SELECT", "INPUT"]).toContain(activeElement);
  });
});

// T043 (feature 021, FR-017): "Cómo se calcula" and every help button work from the keyboard and show where the focus is.
test.describe("disclosures and help buttons from the keyboard", () => {
  test.beforeEach(async ({ page }) => {
    await signInAs(page, "buyer");
    const consoleData = {
      purchasing: { ok: true, data: { as_of: "2026-11-09", weekly_budget: null, policies: [] } },
      demand: { ok: true, data: { exclusions: [], rules: [] } },
      forecast: { ok: true, data: { as_of: "2026-11-09", parameters: [] } },
    };
    await page.route("**/api/policy-console*", (r) => r.fulfill(json(consoleData)));
  });

  const focusRing = (page: Page) =>
    page.evaluate(() => {
      const el = document.activeElement as HTMLElement;
      const s = getComputedStyle(el);
      return { focusVisible: el.matches(":focus-visible"), outline: s.outlineStyle, width: parseFloat(s.outlineWidth), cursor: s.cursor };
    });

  test("'Cómo se calcula' is reached by Tab, shows a focus ring and opens and closes with Enter and Space", async ({ page }) => {
    await page.goto("/panel");
    const summary = page.locator(".mmi-figure summary").first();
    await expect(summary).toBeVisible();
    let reached = false;
    for (let n = 0; n < 120 && !reached; n++) {
      await page.keyboard.press("Tab");
      reached = await summary.evaluate((el) => el === document.activeElement);
    }
    expect(reached, "the summary is in the tab order").toBe(true);
    const ring = await focusRing(page);
    expect(ring.focusVisible).toBe(true);
    expect(ring.outline).not.toBe("none");
    expect(ring.width).toBeGreaterThanOrEqual(2);
    expect(ring.cursor).toBe("pointer");
    const details = summary.locator("xpath=..");
    await page.keyboard.press("Enter");
    await expect(details).toHaveJSProperty("open", true);
    await page.keyboard.press("Enter");
    await expect(details).toHaveJSProperty("open", false);
    await page.keyboard.press("Space");
    await expect(details).toHaveJSProperty("open", true);
  });

  for (const path of ["/panel", "/configuracion"]) {
    test(`every help button on ${path} is in the tab order, shows a focus ring and opens with Enter or Space`, async ({ page }) => {
      await page.goto(path);
      const buttons = page.locator(".mmi-help__button");
      await expect(buttons.first()).toBeVisible();
      const count = await buttons.count();
      for (let n = 0; n < count; n++) {
        const button = buttons.nth(n);
        expect(await button.evaluate((el) => (el as HTMLButtonElement).tabIndex)).toBeGreaterThanOrEqual(0);
        await button.focus();
        await page.keyboard.press("Enter");
        await expect(button).toHaveAttribute("aria-expanded", "true");
        const ring = await focusRing(page);
        expect(ring.focusVisible).toBe(true);
        expect(ring.outline).not.toBe("none");
        expect(ring.width).toBeGreaterThanOrEqual(2);
        expect(ring.cursor).toBe("pointer");
        await page.keyboard.press("Enter");
        await expect(button).toHaveAttribute("aria-expanded", "false");
        await page.keyboard.press("Space");
        await expect(button).toHaveAttribute("aria-expanded", "true");
        await page.keyboard.press("Escape");
      }
    });
  }
});

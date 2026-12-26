import { expect, test } from "@playwright/test";
import { ROUTES, recordCrossOrigin, signInAs } from "./ui-helpers";

/** T006 — SC-006 / FR-009: no request leaves the app's own origin. Extended to every route in T031. */

test("the app root makes no cross-origin request", async ({ page, baseURL }) => {
  const external = recordCrossOrigin(page, new URL(baseURL ?? "http://localhost:5173").origin);
  await signInAs(page, "buyer");
  await page.goto("/");
  await page.waitForLoadState("networkidle");
  await page.evaluate(() => document.fonts.ready);
  expect(external, `third-party requests: ${external.join(", ")}`).toEqual([]);
});

/** Feature 023: the charts, the tabs and the tables of every screen come from the app's own origin too. */
test("no screen makes a cross-origin request", async ({ page, baseURL }) => {
  const external = recordCrossOrigin(page, new URL(baseURL ?? "http://localhost:5173").origin);
  await signInAs(page, "admin");
  for (const path of ROUTES) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
  }
  expect(external).toEqual([]);
});

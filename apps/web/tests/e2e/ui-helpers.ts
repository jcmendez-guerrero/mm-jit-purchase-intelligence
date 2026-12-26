import { expect, type Page } from "@playwright/test";
import { json, overview, signIn } from "./dashboard-mock";

/** MMI 003 helpers: role sign-in, viewport matrix, cross-origin recorder, horizontal-scroll check. Synthetic data only. */

export const ROLES = {
  viewer: ["viewer"],
  buyer: ["viewer", "buyer"],
  approver: ["viewer", "approver"],
  admin: ["viewer", "admin"],
} as const;

export type RoleName = keyof typeof ROLES;

export const VIEWPORTS = [
  { name: "tablet-portrait", width: 768, height: 1024 },
  { name: "tablet-landscape", width: 1024, height: 768 },
  { name: "half-desktop", width: 1280, height: 800 },
  { name: "large-monitor", width: 1920, height: 1080 },
] as const;

/** Every route of the app (contracts/ui-contracts.md §1). */
export const ROUTES = [
  "/panel",
  "/calidad",
  "/propuestas",
  "/escenarios",
  "/costes",
  "/proveedores",
  "/importaciones",
  "/configuracion",
  "/administracion",
] as const;

/** Sign in as a role; calls without a mock answer 404, so screens render their own error states instead of crashing. */
export async function signInAs(page: Page, role: RoleName = "buyer") {
  await signIn(page, [...ROLES[role]]);
  await page.route("**/api/dashboard/overview**", (r) => r.fulfill(json(overview(3))));
  await page.route(/^https?:\/\/[^/]+\/api\/(?!me$|dashboard\/(overview|risk\/page))/, (r) => r.fulfill(json({ detail: "not_found" }, 404)));
}

/** Records every request whose origin differs from the app's origin. */
export function recordCrossOrigin(page: Page, appOrigin: string): string[] {
  const external: string[] = [];
  page.on("request", (req) => {
    const url = req.url();
    if (url.startsWith("data:") || url.startsWith("blob:") || url.startsWith("about:")) return;
    if (new URL(url).origin !== appOrigin) external.push(url);
  });
  return external;
}

/** Fails when the page scrolls horizontally (FR-021). */
export async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "page must not scroll horizontally").toBeLessThanOrEqual(1);
}

/** One page of a list, as the service answers it (contracts/paged-lists-api.md): search over the row's texts, supplier filter and page size. */
export function pageAnswer(rows: Array<object>, url: string) {
  const query = new URL(url).searchParams;
  const q = query.get("q")?.toLowerCase();
  const supplier = query.get("supplier_id");
  const found = (rows as Array<Record<string, unknown>>).filter((r) => (!supplier || r.supplier_id === supplier) && (!q || Object.values(r).some((v) => typeof v === "string" && v.toLowerCase().includes(q))));
  const size = Number(query.get("page_size") ?? 25);
  const page = Math.min(Number(query.get("page") ?? 1), Math.max(1, Math.ceil(found.length / size)));
  return {
    items: found.slice((page - 1) * size, page * size),
    page_info: { total: found.length, total_all: rows.length, page, page_size: size, sort: query.get("sort"), order: query.get("order"), version: "v1", changed: false },
  };
}

type Rows = Array<object> | (() => Array<object>);

/** Answers a paged list (`path` without `/api`). Give a function when the rows change during the test. */
export const mockPage = (page: Page, path: string, rows: Rows) =>
  page.route(`**/api${path}?*`, (r) => r.fulfill(json(pageAnswer(typeof rows === "function" ? rows() : rows, r.request().url()))));

/** The whole list (for the pickers) and its pages. */
export async function mockSuppliers(page: Page, rows: Rows) {
  await page.route("**/api/suppliers", (r) => r.fulfill(json(typeof rows === "function" ? rows() : rows)));
  await mockPage(page, "/suppliers/page", rows);
}

type Lined = { id: string; lines: Array<object> };

const linesAnswer = (lines: Array<object>, url: string) => {
  const all = lines as Array<{ sku: string | null; supplier_id: string; supplier_name: string | null }>;
  const sku = new URL(url).searchParams.get("sku");
  const ids = [...new Set(all.map((l) => l.supplier_id))];
  return { ...pageAnswer(sku === null ? all : all.filter((l) => l.sku === sku), url), supplier_counts: ids.map((id) => ({ supplier_id: id, supplier_name: all.find((l) => l.supplier_id === id)!.supplier_name, count: all.filter((l) => l.supplier_id === id).length })) };
};

/** A proposal, with its lines only when they are asked for, and the pages of its lines. */
export async function mockProposal(page: Page, detail: Lined | (() => Lined)) {
  const now = () => (typeof detail === "function" ? detail() : detail);
  const path = `**/api/proposals/${now().id}`;
  await page.route(`${path}?*`, (r) => r.fulfill(json({ ...now(), lines: [] })));      // lines=none
  await page.route(path, (r) => r.fulfill(json(now())));
  await page.route(`${path}/lines?*`, (r) => r.fulfill(json(linesAnswer(now().lines, r.request().url()))));
}

/** A scenario read without its lines, and the pages of its lines. */
export async function mockScenario(page: Page, detail: () => { id: string; results: Array<{ supplier_id: string; supplier_name: string | null; lines: Array<object> }> }) {
  const path = `**/api/scenarios/${detail().id}`;
  await page.route(`${path}?*`, (r) => r.fulfill(json({ ...detail(), results: detail().results.map((g) => ({ ...g, lines: [] })) })));
  await page.route(`${path}/lines?*`, (r) =>
    r.fulfill(json(linesAnswer(detail().results.flatMap((g) => g.lines.map((l) => ({ ...l, supplier_id: g.supplier_id, supplier_name: g.supplier_name }))), r.request().url()))));
}

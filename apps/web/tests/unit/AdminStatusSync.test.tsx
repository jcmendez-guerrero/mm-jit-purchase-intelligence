// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AdminStatus, api, SyncKindStatus } from "../../src/api/client";
import { AdminStatusScreen } from "../../src/features/admin/AdminStatusScreen";

// Feature 022 (T077): the "Recogida de datos de Siweb" table: progress, failure text and loading error. Synthetic values only.

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const down = { ok: false as const, error: "downstream_unavailable" };
const base = { stock_snapshots: { latest_day: null, rows: 0 }, movements: { rows: 0, quarantined: 0, latest_at: null }, aggregates: { refreshed_at: null } };

const row = (over: Partial<SyncKindStatus>): SyncKindStatus => ({
  kind: "products", state: "committed", reason: null, last_run_at: "2026-12-20T03:00:00+00:00", last_success_at: "2026-12-20T03:00:00+00:00",
  processed: null, expected: null, stored: 0, known: 0, in_review: 0, first_load_done: true, ...over,
});

function show(freshness: AdminStatus["freshness"]) {
  vi.spyOn(api, "getAdminStatus").mockResolvedValue({
    freshness, import_jobs: down, model_runs: down, policy_history: down, role_mirror: down,
    cost: { budget_eur: 120, guardrails: { min_replicas: 0, max_replicas: 1, job_parallelism: 1 } },
  });
  vi.spyOn(api, "getOpsSettings").mockRejectedValue(new Error("no thresholds"));
  render(<AdminStatusScreen />);
}

describe("administration status: Siweb collection", () => {
  it("shows progress per kind in the collection order", async () => {
    show({ ok: true, data: { ...base, sync: [
      row({ kind: "lots", state: "partial", reason: "budget", processed: 120, expected: 900, in_review: 2, first_load_done: false }),
      row({ kind: "warehouses" }),
    ] } });
    const table = await screen.findByRole("table", { name: "Recogida de datos de Siweb" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows[0]?.textContent).toContain("Almacenes");
    expect(rows[1]?.textContent).toContain("Lotes y stock");
    expect(rows[1]?.textContent).toContain("120 de 900");
    expect(rows[1]?.textContent).toContain("Sin cupo de peticiones");
    expect(rows[1]?.textContent).toContain("En curso");
  });

  it("explains a failure and a blocked kind in Spanish, never with a code", async () => {
    show({ ok: true, data: { ...base, sync: [
      row({ kind: "movements", state: "failed", reason: "contract_drift", last_success_at: "2026-12-19T03:00:00+00:00" }),
      row({ kind: "variants", state: "blocked", reason: "check_required", last_success_at: null, first_load_done: false }),
    ] } });
    const table = await screen.findByRole("table", { name: "Recogida de datos de Siweb" });
    expect(table.textContent).toContain("El ERP ha cambiado la forma de sus datos");
    expect(table.textContent).toContain("Falta la comprobación inicial");
    expect(table.textContent).toContain("Nunca");
    expect(within(table).getByRole("columnheader", { name: "Último intento" })).toBeTruthy();
    expect(table.textContent).toContain("20/12/26, 4:00");          // the time of the failed attempt
    expect(table.textContent).not.toMatch(/contract_drift|check_required/);
  });

  it("says since when no collection has reported, after 30 hours", async () => {
    const hoursAgo = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString();
    show({ ok: true, data: { ...base, sync: [row({ last_run_at: hoursAgo(31) }), row({ kind: "lots", last_run_at: hoursAgo(80) })] } });
    expect(await screen.findByText(/Ninguna recogida ha informado desde el/)).toBeTruthy();
    cleanup();
    show({ ok: true, data: { ...base, sync: [row({ last_run_at: hoursAgo(29) }), row({ kind: "lots", last_run_at: hoursAgo(80) })] } });
    await screen.findByRole("table", { name: "Recogida de datos de Siweb" });
    expect(screen.queryByText(/Ninguna recogida ha informado desde el/)).toBeNull();
  });

  it("says so when there is no collection yet and when the status could not be loaded", async () => {
    show({ ok: true, data: { ...base, sync: [] } });
    expect(await screen.findByText("Todavía no se ha recogido nada del ERP.")).toBeTruthy();
    cleanup();
    show(down);
    const section = await screen.findByRole("region", { name: "Recogida de datos de Siweb" });
    expect(within(section).getByRole("status").textContent).toBeTruthy();
  });
});

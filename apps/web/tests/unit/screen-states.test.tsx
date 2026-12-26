// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { MemoryRouter, Navigate, Route, Routes } from "react-router-dom";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "../../src/api/client";
import { AdminStatusScreen } from "../../src/features/admin/AdminStatusScreen";
import { AuditScreen } from "../../src/features/admin/AuditScreen";
import { CostsScreen } from "../../src/features/costs/CostsScreen";
import { DashboardScreen } from "../../src/features/dashboard/DashboardScreen";
import { ImportScreen } from "../../src/features/imports/ImportScreen";
import { PoliciesScreen } from "../../src/features/policies/PoliciesScreen";
import { ProposalsScreen } from "../../src/features/proposals/ProposalsScreen";
import { QualityScreen } from "../../src/features/quality/QualityScreen";
import { ScenariosScreen } from "../../src/features/scenarios/ScenariosScreen";
import { SuppliersScreen } from "../../src/features/suppliers/SuppliersScreen";
import "../../src/i18n";
import { mockPages, pageInfo, renderAt } from "./paged";

// T011 (feature 012, FR-011): every data screen has loading, empty and error states with a retry.

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const featuresDir = join(__dirname, "..", "..", "src", "features");

/** Screens that handle their own state on purpose. A name may only leave this list. */
const OWN_STATE_SCREENS: Record<string, string> = {
  "admin/AdminScreen.tsx": "only lays out the tabs: each panel inside it has its own states",
  "localload/LocalLoadScreen.tsx": "local-only loader: state is per file kind (busy, error, empty) and the screen is absent in cloud",
};

function screens(): string[] {
  return readdirSync(featuresDir, { withFileTypes: true })
    .filter((d) => d.isDirectory())
    .flatMap((d) => readdirSync(join(featuresDir, d.name)).filter((f) => f.endsWith("Screen.tsx")).map((f) => `${d.name}/${f}`));
}

describe("every screen presents its states through the shared component", () => {
  it.each(screens())("%s uses ScreenState (or is a documented exception)", (rel) => {
    const source = readFileSync(join(featuresDir, rel), "utf8");
    if (OWN_STATE_SCREENS[rel]) return;
    expect(source.includes("ScreenState") || source.includes("useTableView"), `${rel} must render loading, empty and error through ui/ScreenState or a table paged by the service`).toBe(true);
  });

  it("documented exceptions still exist and still bypass the shared component", () => {
    for (const rel of Object.keys(OWN_STATE_SCREENS)) {
      expect(screens()).toContain(rel);
      expect(readFileSync(join(featuresDir, rel), "utf8").includes("ScreenState"), `${rel} now uses ScreenState: remove it from the exceptions`).toBe(false);
    }
  });
});

describe("AuditScreen states (Spanish)", () => {
  it("shows a placeholder while loading", () => {
    mockPages({ "/admin/audit": () => new Promise(() => undefined) });
    renderAt(<AuditScreen />);
    expect(screen.getByRole("status").getAttribute("aria-label")).toBe("Cargando datos");
  });

  it("shows a Spanish error with a working retry", async () => {
    let failed = false;
    const get = mockPages({ "/admin/audit": (q) => {
      if (failed) return { items: [], next_cursor: null, page_info: pageInfo(q, 0) };
      failed = true;
      return Promise.reject(new ApiError(500, "internal_error"));
    } });
    renderAt(<AuditScreen />);
    expect((await screen.findByRole("alert")).textContent).toContain("No se han podido cargar los datos");
    fireEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
    expect(await screen.findByText("No hay entradas para estos filtros.")).toBeTruthy();
  });
});

// T038 (feature 021, FR-009–FR-011): a failed screen load leaves no placeholder behind, and a role refusal shows only the no-access view.
describe("a failed screen load renders exactly one state", () => {
  beforeAll(() => {
    class RO {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
    (globalThis as unknown as { ResizeObserver: typeof RO }).ResizeObserver = RO;
  });

  const roles = ["viewer", "buyer", "approver", "admin"];
  const SCREENS: [string, () => React.ReactElement][] = [
    ["PoliciesScreen", () => <Routes><Route path="/" element={<Navigate to="/configuracion" replace />} /><Route path="/configuracion/:tab?" element={<PoliciesScreen userRoles={roles} />} /></Routes>],
    ["CostsScreen", () => <CostsScreen userRoles={roles} />],
    ["ProposalsScreen", () => <ProposalsScreen userRoles={roles} />],
    ["SuppliersScreen", () => <SuppliersScreen userRoles={roles} />],
    ["ScenariosScreen", () => <ScenariosScreen userRoles={roles} />],
    ["QualityScreen", () => <QualityScreen userRoles={roles} />],
    ["ImportScreen", () => <ImportScreen userRoles={roles} />],
    ["AdminStatusScreen", () => <AdminStatusScreen />],
    ["DashboardScreen", () => <DashboardScreen userRoles={roles} />],
  ];

  /** Every API call of the client fails with the same error. */
  const failAll = (err: ApiError) => {
    for (const name of Object.getOwnPropertyNames(Object.getPrototypeOf(api))) {
      if (name !== "constructor" && typeof (api as unknown as Record<string, unknown>)[name] === "function") {
        vi.spyOn(api as unknown as Record<string, () => Promise<unknown>>, name).mockRejectedValue(err);
      }
    }
  };
  const placeholder = (c: HTMLElement) => c.querySelector('[aria-busy="true"], .mmi-skeleton');

  it.each(SCREENS)("%s: an error shows one retry and no placeholder", async (name, ui) => {
    failAll(new ApiError(500, "internal_error"));
    const { container } = render(<MemoryRouter>{ui()}</MemoryRouter>);
    expect(await screen.findByRole("button", { name: "Reintentar" })).toBeTruthy();
    await waitFor(() => expect(placeholder(container)).toBeNull());
    expect(screen.getAllByRole("button", { name: "Reintentar" })).toHaveLength(1);
    if (name !== "PoliciesScreen") expect(screen.queryByRole("tablist")).toBeNull();      // its tabs stay: only the open one failed (023)
    expect(screen.queryByText("No hay costes de proveedor registrados.")).toBeNull();      // T041: no empty list under the error
  });

  it.each(SCREENS)("%s: a role refusal shows only the no-access view", async (name, ui) => {
    failAll(new ApiError(403, "auth_forbidden_role"));
    const { container } = render(<MemoryRouter>{ui()}</MemoryRouter>);
    expect(await screen.findByText("Tu rol no permite ver esta sección.")).toBeTruthy();
    await waitFor(() => expect(placeholder(container)).toBeNull());
    expect(screen.getByRole("link", { name: "Ir al panel de control" })).toBeTruthy();
    if (name !== "PoliciesScreen") expect(screen.queryByRole("tablist")).toBeNull();      // its tabs stay: only the open one failed (023)
    expect(screen.queryByRole("button", { name: "Reintentar" })).toBeNull();
    expect(screen.queryAllByRole("table")).toHaveLength(0);
  });
});

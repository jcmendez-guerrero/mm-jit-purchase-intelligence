// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, DashboardSku } from "../../src/api/client";
import { SkuDetailPage } from "../../src/features/dashboard/SkuDetailPage";
import "../../src/i18n";

const sku = (over: Partial<DashboardSku> = {}): DashboardSku => ({
  sku: "SYN-001",
  name: "Producto sintético",
  stock: { on_hand: 15 },
  coverage: { days: "5.00", basis: "actual_90d" },
  demand: { units: 84, days: 28 },
  forecast: { daily_mean: "2.00", days: 28 },
  supplier: { id: "sup-a", name: "Proveedor Sintético A" },
  expiry_lots: [
    { batch: "L1", quantity: 10, expiry_date: "2027-12-20", band: "later" },
    { batch: "L2", quantity: 5, expiry_date: "2026-11-19", band: "d0_30" },
  ],
  states: [],
  ...over,
});

const show = (path = "/panel/skus/SYN-001") =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/panel/skus/:sku" element={<SkuDetailPage />} />
      </Routes>
    </MemoryRouter>,
  );

beforeEach(() => {
  vi.spyOn(api, "getSkuDemand").mockResolvedValue({ from: "2026-11-01", to: "2026-11-09", estimated: [], series: [] });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("SKU detail page", () => {
  it("is titled by the SKU and shows stock, coverage, demand, forecast, supplier and the lots by band", async () => {
    const spy = vi.spyOn(api, "getDashboardSku").mockResolvedValue(sku({ cost: { value: "40.00", estimated: false, unit_cost: "2.00" } }));
    const { container } = show();
    const card = (await screen.findByRole("heading", { name: "Existencias" })).closest("article")!;
    expect(card.textContent).toContain("15 uds.");
    expect(spy).toHaveBeenCalledWith("SYN-001");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toContain("SYN-001");
    expect(container.textContent).toMatch(/Proveedor: Proveedor Sintético A/);
    expect(container.textContent).toMatch(/Cobertura5,0 díasBase: ventas de los últimos 90 días/);
    expect(screen.getByText("0 a 30 días")).toBeTruthy();
    const lots = screen.getByRole("table", { name: "Lotes y caducidades" });
    expect(lots.textContent!.indexOf("L2")).toBeLessThan(lots.textContent!.indexOf("L1"));                 // what expires first, first
    expect(container.textContent).toMatch(/40,00/);
  });

  it("shows no cost line when the response carries none, and explains the states", async () => {
    vi.spyOn(api, "getDashboardSku").mockResolvedValue(sku({ states: ["no_demand_history"], coverage: null, forecast: null }));
    const { container } = show();
    await screen.findByText(/Este producto no tiene historial de demanda/);
    expect(container.textContent).not.toMatch(/Valor en stock/);
    expect(container.textContent).toMatch(/Sin demanda para calcular la cobertura/);
  });

  it("keeps the page when only the demand history fails, and asks again on request", async () => {
    vi.spyOn(api, "getDashboardSku").mockResolvedValue(sku());
    const demand = vi.spyOn(api, "getSkuDemand").mockRejectedValue(new Error("x"));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Reintentar" }));
    expect(demand).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("heading", { name: "Existencias" })).toBeTruthy();
  });

  it("says the product does not exist on a 404 and shows nothing else", async () => {
    vi.spyOn(api, "getDashboardSku").mockRejectedValue(new ApiError(404, "sku_not_found"));
    const { container } = show("/panel/skus/NOPE-1");
    await screen.findByText(/No existe ningún producto con la referencia NOPE-1/);
    expect(container.textContent).not.toMatch(/Existencias/);
  });
});

describe("SKU detail page for unlimited stock (feature 022)", () => {
  it("says the stock is unlimited instead of showing a figure", async () => {
    vi.spyOn(api, "getDashboardSku").mockResolvedValue(sku({ stock: { on_hand: null }, coverage: null, is_infinite_stock: true }));
    show();
    expect(await screen.findByText(/Stock: Ilimitado/)).toBeTruthy();
    expect(screen.queryByText("Sin existencias registradas.")).toBeNull();
  });

  it("labels a product of a local file and never calls its sales the ERP's (T099)", async () => {
    vi.spyOn(api, "getDashboardSku").mockResolvedValue(sku({ origin: "local_export" }));
    const { container } = show();
    expect(await screen.findByText("Producto de la carga local")).toBeTruthy();
    expect(await screen.findByText(/no del ERP/)).toBeTruthy();
    expect(container.textContent).not.toMatch(/ventas reales del ERP/i);
  });

  it("never shows a supplier id when the name is not known (T126)", async () => {
    vi.spyOn(api, "getDashboardSku").mockResolvedValue(sku({ supplier: { id: "sup-a", name: null } }));
    const { container } = show();
    expect(await screen.findByText("Proveedor: Proveedor sin nombre")).toBeTruthy();
    expect(container.textContent).not.toContain("sup-a");
  });

  it("draws the forecast of a product that has no sales (T124)", async () => {
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    vi.spyOn(api, "getDashboardSku").mockResolvedValue(sku());
    vi.spyOn(api, "getSkuDemand").mockResolvedValue({ from: "2026-11-01", to: "2026-11-11", series: [], estimated: [{ day: "2026-11-10", mean: "2.0", upper: "4.0", kind: "forecast" }, { day: "2026-11-11", mean: "2.0", upper: "4.0", kind: "forecast" }] });
    show();
    expect(await screen.findByText(/No hay demanda.*Previsión para los próximos 2 días/)).toBeTruthy();
    expect(screen.getByRole("application", { name: "Demanda diaria real y previsión" })).toBeTruthy();
    vi.unstubAllGlobals();
  });
});

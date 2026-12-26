// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, DrillRequest, DrillResponse, type PageInfo } from "../../src/api/client";
import { DrillDownPanel } from "../../src/features/dashboard/DrillDownPanel";
import "../../src/i18n";

type Answer = DrillResponse & { page_info: PageInfo };
const rows = (from: number, n: number): DrillResponse["rows"] =>
  Array.from({ length: n }, (_, i) => ({ sku: `SYN-${String(from + i).padStart(3, "0")}`, name: `Variante ${from + i}`, figure: "10.00" }));
const page = ({ page: at = 1, ...over }: Partial<DrillResponse> & { page?: number }): Answer => ({
  kind: "inventory_value", truncated: false, total: 2, sum: "20.00", rows: rows(1, 2), ...over,
  page_info: { total: over.total ?? 2, total_all: over.total ?? 2, page: at, page_size: 25, sort: null, order: null, version: "v", changed: false },
});
const show = (request: DrillRequest = { kind: "inventory_value" }, canExport = true) =>
  render(<MemoryRouter><DrillDownPanel request={request} title="Productos" onOpenProduct={() => {}} onClose={() => {}} canExport={canExport} /></MemoryRouter>);
const answer = (a: Answer) => vi.spyOn(api, "getPage").mockResolvedValue(a as never);
const paged = () => vi.spyOn(api, "getPage").mockImplementation(async (_, q) => page({ total: 120, page: q.page, rows: rows((q.page - 1) * 25 + 1, 25) }) as never);

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("drill-down shows products by SKU", () => {
  it("never shows the internal id, in the text or in the button names", async () => {
    answer(page({}));
    const { container } = show();
    await screen.findByText(/SYN-001/);
    expect(container.textContent).not.toMatch(/#\d|9000\d\d/);
    expect(screen.getByRole("button", { name: /Ver detalle SYN-002/ })).toBeTruthy();
  });

  it("says 'Sin SKU' instead of falling back to the id when a product has none", async () => {
    answer(page({ rows: [{ sku: null, name: "Sin código", figure: "1.00" }], total: 1 }));
    const { container } = show();
    await screen.findByText(/Sin SKU/);
    expect(container.textContent).not.toMatch(/9000\d\d/);
  });

  it("pages forward and back, and gives the number of products", async () => {
    const spy = paged();
    show();
    await screen.findByText("SYN-001");
    expect(screen.getByText("Filas: 120")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Anterior" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Siguiente" }));
    await screen.findByText("SYN-026");
    expect(spy).toHaveBeenLastCalledWith("/dashboard/drilldown", expect.objectContaining({ page: 2 }));
    fireEvent.click(screen.getByRole("button", { name: "Anterior" }));
    await screen.findByText("SYN-001");
  });
});

describe("drill-down sorting is done by the server", () => {
  it("asks the server for the chosen order, from the first page", async () => {
    const spy = paged();
    show();
    await screen.findByText("SYN-001");
    fireEvent.click(screen.getByRole("button", { name: "Siguiente" }));
    await screen.findByText("SYN-026");
    const header = () => within(screen.getByRole("columnheader", { name: /Producto/ })).getByRole("button");
    fireEvent.click(header());
    await waitFor(() => expect(spy).toHaveBeenLastCalledWith("/dashboard/drilldown", expect.objectContaining({ sort: "name", order: "asc", page: 1 })));
    fireEvent.click(header());
    await waitFor(() => expect(spy).toHaveBeenLastCalledWith("/dashboard/drilldown", expect.objectContaining({ sort: "name", order: "desc", page: 1 })));
  });

  it("sends no sort until the user picks one", async () => {
    const spy = answer(page({}));
    show();
    await screen.findByText(/SYN-001/);
    expect(spy.mock.calls[0]![1]).not.toHaveProperty("sort");
  });

  it("offers the order by an amount only to roles that see costs", async () => {
    answer(page({}));
    const buyer = show();
    await screen.findByText(/SYN-001/);
    expect(within(screen.getByRole("columnheader", { name: /Valor/ })).queryByRole("button")).toBeTruthy();
    buyer.unmount();
    show({ kind: "inventory_value" }, false);
    await screen.findByText(/SYN-001/);
    expect(within(screen.getByRole("columnheader", { name: /Valor/ })).queryByRole("button")).toBeNull();
  });

  it("shows the total of every row, in euros for an amount of money and as units otherwise, and no total when the server sent none", async () => {
    const spy = answer(page({ kind: "expiry_band", sum: "60.00" }));
    const money = show({ kind: "expiry_band", band: "d0_30" });
    await screen.findByText(/Total: 60,00/);
    expect(money.container.textContent).toMatch(/Total: 60,00\s€/);
    expect(money.container.textContent).toMatch(/10,00\s€/);                       // the rows are euros too, not bare numbers
    money.unmount();
    spy.mockResolvedValue(page({ kind: "demand", sum: "239", rows: rows(1, 2).map((r) => ({ ...r, figure: "180" })) }) as never);
    const units = show({ kind: "demand" });
    await screen.findByText("Total: 239");
    units.unmount();
    spy.mockResolvedValue(page({ kind: "inventory_value", sum: null, rows: rows(1, 2).map((r) => ({ ...r, figure: null })) }) as never);
    const hidden = show();
    await screen.findByText(/SYN-001/);
    expect(hidden.container.textContent).not.toMatch(/Total:/);
  });
});

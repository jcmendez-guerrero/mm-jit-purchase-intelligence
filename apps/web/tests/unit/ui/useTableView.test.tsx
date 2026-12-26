// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, type PageInfo, type PageRequest } from "../../../src/api/client";
import { DataTable, type Column } from "../../../src/ui/DataTable";
import { SEARCH_WAIT_MS, useTableView, type TableFilter } from "../../../src/ui/useTableView";
import "../../../src/i18n";

/** T049 — a list paged by the service: address, waiting, late answers, versions and refusals (data-model.md). */

interface Row { sku: string }
interface Answer { page_info: PageInfo; items: Row[] }
const columns: Column<Row>[] = [
  { id: "sku", header: "SKU", cell: (r) => r.sku },
  { id: "cost", header: "Coste", cell: () => "—" },
];
const filters: TableFilter[] = [{ param: "estado", query: "status", label: "Estado", options: [{ value: "ok", label: "Correcto" }] }];
const info = (q: PageRequest, extra: Partial<PageInfo> = {}): PageInfo => ({ total: 120, total_all: 10000, page: q.page, page_size: q.page_size, sort: null, order: null, version: "v1", changed: false, ...extra });
const answer = (q: PageRequest, extra: Partial<PageInfo> = {}): Answer => ({ page_info: info(q, extra), items: [{ sku: `SKU-${q.page}` }] });

let load: ReturnType<typeof vi.fn<(q: PageRequest) => Promise<Answer>>>;
const Screen = ({ memory = [] as string[], prefixed = false }) => {
  const view = useTableView<Answer>({ id: "prueba", load, sorts: ["sku", "cost"], filters, inMemory: memory, prefixed });
  return <DataTable id="prueba" ariaLabel="Lista" columns={columns} rows={view.answer?.items ?? []} rowKey={(r) => r.sku} view={view} />;
};
const show = async (path = "/lista", props: React.ComponentProps<typeof Screen> = {}) => {
  const router = createMemoryRouter([{ path: "/lista", element: <Screen {...props} /> }], { initialEntries: [path] });
  render(<RouterProvider router={router} />);
  await act(() => vi.advanceTimersByTimeAsync(0));
  return router;
};
const settle = (ms = 0) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(() => {
  vi.useFakeTimers();
  localStorage.clear();
  load = vi.fn((q: PageRequest) => Promise.resolve(answer(q)));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("useTableView", () => {
  it("restores search, filter, sort and page from the address", async () => {
    await show("/lista?buscar=pienso&orden=sku&sentido=descendente&pagina=2&estado=ok");
    expect(load).toHaveBeenCalledTimes(1);
    expect(load).toHaveBeenCalledWith({ page: 2, page_size: 50, q: "pienso", sort: "sku", order: "desc", status: "ok" });
    expect(screen.getByText("120 de 10.000")).toBeTruthy();
    expect(screen.getByText("Estado: Correcto")).toBeTruthy();
  });

  it("counts two quick clicks on a header as two, even before the first one is drawn", async () => {
    const router = await show();
    const header = screen.getByRole("columnheader", { name: /SKU/ }).querySelector("button")!;
    await act(async () => {
      header.click();
      header.click();
    });
    expect(router.state.location.search).toBe("?orden=sku&sentido=descendente");
    expect(load).toHaveBeenLastCalledWith({ page: 1, page_size: 50, sort: "sku", order: "desc" });
  });

  it("names the values it does not understand and leaves them out", async () => {
    await show("/lista?orden=inventado&pagina=-3&estado=otro");
    expect(load).toHaveBeenCalledWith({ page: 1, page_size: 50 });
    expect(screen.getByRole("note").textContent).toContain("orden, pagina, estado");
  });

  it("waits after typing, writes the address and goes back to page 1", async () => {
    const router = await show("/lista?pagina=3");
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "pi" } });
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "pienso" } });
    await settle(SEARCH_WAIT_MS - 1);
    expect(load).toHaveBeenCalledTimes(1);
    await settle(1);
    expect(load).toHaveBeenCalledTimes(2);
    expect(router.state.location.search).toBe("?buscar=pienso");
  });

  it("shows only the answer to the last request and keeps the rows meanwhile", async () => {
    const router = await show();
    const waiting: Array<(a: Answer) => void> = [];
    load.mockImplementation(() => new Promise((resolve) => waiting.push(resolve)));
    await act(() => router.navigate("/lista?pagina=2"));
    await act(() => router.navigate("/lista?pagina=3"));
    expect(screen.getByText("SKU-1")).toBeTruthy();
    expect(screen.getByRole("region").getAttribute("aria-busy")).toBe("true");
    waiting[1]!(answer({ page: 3, page_size: 50 }));
    waiting[0]!(answer({ page: 2, page_size: 50 }));
    await settle();
    expect(screen.getByText("SKU-3")).toBeTruthy();
    expect(screen.getByRole("region").getAttribute("aria-busy")).toBe("false");
  });

  it("sends the version with later pages and offers to refresh when the list changed", async () => {
    await show();
    load.mockImplementation((q) => Promise.resolve(answer(q, { version: "v2", changed: q.version === "v1" })));
    fireEvent.click(screen.getByRole("button", { name: "Siguiente" }));
    await settle();
    expect(load).toHaveBeenLastCalledWith({ page: 2, page_size: 50, version: "v1" });
    fireEvent.click(screen.getByRole("button", { name: "Actualizar" }));
    await settle();
    expect(load).toHaveBeenLastCalledWith({ page: 2, page_size: 50 });
    expect(screen.queryByRole("button", { name: "Actualizar" })).toBeNull();
  });

  it("drops a sort the role may not use and says so", async () => {
    load.mockImplementation((q) => (q.sort ? Promise.reject(new ApiError(403, "role_not_allowed")) : Promise.resolve(answer(q))));
    const router = await show("/lista?orden=cost");
    await settle();
    expect(screen.getByText("SKU-1")).toBeTruthy();
    expect(router.state.location.search).toBe("");
    expect(screen.getByRole("note").textContent).toContain("orden");
  });

  it("keeps personal data out of the address", async () => {
    const router = await show("/lista", { memory: ["buscar"] });
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "persona" } });
    await settle(SEARCH_WAIT_MS);
    expect(load).toHaveBeenLastCalledWith({ page: 1, page_size: 50, q: "persona" });
    expect(router.state.location.search).toBe("");
    expect(JSON.stringify(localStorage)).not.toContain("persona");
  });

  it("prefixes the parameters when a screen has several tables", async () => {
    const router = await show("/lista?prueba.pagina=2", { prefixed: true });
    expect(load).toHaveBeenCalledWith({ page: 2, page_size: 50 });
    fireEvent.click(screen.getByRole("button", { name: "SKU" }));
    await settle();
    expect(router.state.location.search).toBe("?prueba.orden=sku");
  });

  it("names the active filters when nothing matches and removes them", async () => {
    load.mockImplementation((q) => Promise.resolve({ page_info: info(q, { total: q.status ? 0 : 1, total_all: 1 }), items: q.status ? [] : [{ sku: "SKU-1" }] }));
    await show("/lista?estado=ok");
    expect(screen.getByText("Filtros activos: Estado: Correcto.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Quitar filtros" }));
    await settle();
    expect(screen.getByText("SKU-1")).toBeTruthy();
  });

  it("offers a retry after a failure", async () => {
    load.mockRejectedValueOnce(new ApiError(503, "unknown"));
    await show();
    expect(screen.getByRole("alert")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    await settle();
    expect(screen.getByText("SKU-1")).toBeTruthy();
  });

  it("does not offer pages after the last one the service can open", async () => {
    const Limited = () => {
      const view = useTableView<Answer>({ id: "prueba", load, sorts: [] });
      return <DataTable id="prueba" ariaLabel="Lista" columns={columns} rows={view.answer?.items ?? []} rowKey={(r) => r.sku} view={view} lastPage={2} />;
    };
    render(<RouterProvider router={createMemoryRouter([{ path: "/lista", element: <Limited /> }], { initialEntries: ["/lista?pagina=2"] })} />);
    await settle();
    expect((screen.getByRole("button", { name: "Siguiente" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("names a filter that no longer exists, but not what belongs to the screen (T112)", async () => {
    await show("/lista?estado=ok&antiguo=x&sku=SYN-1&otra.buscar=x");
    expect(screen.getByRole("note").textContent).toMatch(/antiguo/);
    expect(screen.getByRole("note").textContent).not.toMatch(/sku|otra|estado/);
    cleanup();
    await show("/lista?prueba.antiguo=x&prueba.estado=ok&otro=x", { prefixed: true });
    expect(screen.getByRole("note").textContent).toMatch(/prueba\.antiguo/);
    expect(screen.getByRole("note").textContent).not.toMatch(/otro|estado/);
  });

  it("sends one character only where the service accepts it (T116)", async () => {
    const One = () => {
      const view = useTableView<Answer>({ id: "prueba", load, sorts: [], minSearch: 1 });
      return <p>{view.ignored.join()}</p>;
    };
    render(<RouterProvider router={createMemoryRouter([{ path: "/", element: <One /> }], { initialEntries: ["/?buscar=a"] })} />);
    await settle();
    expect(load).toHaveBeenLastCalledWith({ page: 1, page_size: 50, q: "a" });
    cleanup();
    await show("/lista?buscar=a");
    expect(load).toHaveBeenLastCalledWith({ page: 1, page_size: 50 });
  });
});

it("says how many rows a paged table without toolbar has (T123)", () => {
  render(<DataTable id="grafico" ariaLabel="Lista" columns={columns} rows={Array.from({ length: 1096 }, (_, i) => ({ sku: `S${i}` }))} rowKey={(r) => r.sku} hideToolbar />);
  expect(screen.getByText("Filas: 1.096")).toBeTruthy();
});

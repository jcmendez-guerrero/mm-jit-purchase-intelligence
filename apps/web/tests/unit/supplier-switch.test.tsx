// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, type DeactivationPreview, ApiError, OverrideView, SupplierSummary, SupplierTermsView, TermsDoc } from "../../src/api/client";
import { SuppliersScreen } from "../../src/features/suppliers/SuppliersScreen";
import "../../src/i18n";
import { listOf, mockPages } from "./paged";

const terms: TermsDoc = {
  min_order_value: "150.0000", min_qty_for_delivery: null, free_delivery_threshold: null, delivery_charge: "9.5000", order_days: [1], delivery_schedule: null,
  lead_time_days: 3, order_cutoff_time: null, delivery_weekdays: [], discounts: [], payment_terms_days: null, preferred: true, reliability: null, disabled: false, valid_to: null,
};
const suppliers: SupplierSummary[] = [
  { id: "s1", name: "Proveedor Sintético A", terms, version: 2 },
  { id: "s2", name: "Proveedor Sintético B", terms: null, version: 0 },
];
const view = (version = 2): SupplierTermsView => ({
  supplier_id: "s1", version, current: terms,
  history: [
    { version: 1, valid_from: "2026-01-01T00:00:00Z", valid_to: null, source: "erp", reason: "alta inicial", changed_by: "buyer-1", terms },
    { version: 2, valid_from: "2026-06-01T00:00:00Z", valid_to: null, source: "manual", reason: "nuevo transportista", changed_by: "buyer-2", terms },
  ],
});
const override: OverrideView = {
  sku: "SYN-0001", supplier_id: "s1", version: 1, history: [],
  override: { pack_multiple: 12, min_qty_units: null, lead_time_days: null, payment_terms_days: null, preferred: null, reliability: null, disabled: null },
  effective: {
    lead_time_days: 3, pack_multiple: 12, min_qty_units: null, payment_terms_days: null, preferred: true, reliability: null, disabled: false,
    sources: { lead_time_days: "supplier", pack_multiple: "override", preferred: "supplier", disabled: "default" },
    conflicts: [{ field: "pack_multiple", erp_value: 6, local_value: 12, winner: "local" }], supplier_version: 2, override_version: 1, flags: [],
  },
};

beforeEach(() => {
  vi.spyOn(api, "getSuppliers").mockResolvedValue(suppliers);
  vi.spyOn(api, "getSupplierTerms").mockResolvedValue(view());
  vi.spyOn(api, "getOverrideTerms").mockResolvedValue(override);
  mockPages({ "/suppliers/page": listOf(suppliers) });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const start = async (path = "/proveedores", userRoles = ["viewer", "buyer"]) => {
  const router = createMemoryRouter([{ path: "/proveedores", element: <SuppliersScreen userRoles={userRoles} /> }], { initialEntries: [path] });
  render(<RouterProvider router={router} />);
  await screen.findByRole("button", { name: "Proveedor Sintético A" });
  return router;
};
const btn = (n: string) => screen.getByRole("button", { name: n });
const lead = () => screen.getByLabelText("Plazo de entrega (días)") as HTMLInputElement;
const discard = () => fireEvent.click(btn("Descartar cambios"));

describe("another supplier never receives what was typed for the previous one", () => {
  it("closes the exception loaded for the previous supplier", async () => {
    await start("/proveedores?proveedor=s1");
    await screen.findByText("Condiciones de Proveedor Sintético A");
    fireEvent.change(document.getElementById("o-sku")!, { target: { value: "SYN-0001" } });
    fireEvent.click(document.getElementById("o-sku")!.closest(".mmi-cluster")!.querySelector("button")!);
    await waitFor(() => expect(document.getElementById("o-pack")).toBeTruthy());
    fireEvent.click(btn("Proveedor Sintético B"));
    await screen.findByText("Condiciones de Proveedor Sintético B");
    expect(document.getElementById("o-pack")).toBeNull();
  });

  it("shows no terms, and lets nobody edit them, when those of the new supplier fail to load", async () => {
    vi.spyOn(api, "getSupplierTerms").mockImplementation(async (id) => {
      if (id === "s2") throw new ApiError(500, "x");
      return view();
    });
    await start("/proveedores?proveedor=s1");
    await waitFor(() => expect(lead().value).toBe("3"));
    fireEvent.click(btn("Proveedor Sintético B"));
    await screen.findByText("Condiciones de Proveedor Sintético B");
    await screen.findByRole("alert");
    expect(lead().value).toBe("");
    expect(lead().disabled).toBe(true);
  });

  it("ignores a late answer for the previous supplier", async () => {
    let late!: (v: SupplierTermsView) => void;
    vi.spyOn(api, "getSupplierTerms").mockImplementation((id) =>
      id === "s1" ? new Promise((r) => { late = r; }) : Promise.resolve({ ...view(0), supplier_id: "s2", current: { ...terms, lead_time_days: 9 } }));
    await start("/proveedores?proveedor=s1");
    await screen.findByText("Condiciones de Proveedor Sintético A");
    fireEvent.click(btn("Proveedor Sintético B"));
    await waitFor(() => expect(lead().value).toBe("9"));
    await act(async () => late(view()));
    expect(lead().value).toBe("9");
  });
});

describe("half-typed terms", () => {
  const typed = async (router: Awaited<ReturnType<typeof start>>) => {
    await waitFor(() => expect(lead().value).toBe("3"));
    fireEvent.change(lead(), { target: { value: "7" } });
    return router;
  };

  it("are asked about before another supplier opens, even when the whole list failed to load", async () => {
    vi.spyOn(api, "getSuppliers").mockRejectedValue(new ApiError(500, "x"));
    const router = await start();
    fireEvent.click(btn("Proveedor Sintético A"));
    await typed(router);
    fireEvent.click(btn("Proveedor Sintético B"));
    expect(await screen.findByText("Condiciones de Proveedor Sintético A")).toBeTruthy();
    expect(lead().value).toBe("7");
    discard();
    expect(await screen.findByText("Condiciones de Proveedor Sintético B")).toBeTruthy();
  });

  it("are still there after the form of a new supplier was opened and cancelled, and cannot be saved meanwhile", async () => {
    await typed(await start("/proveedores?proveedor=s1", ["viewer", "buyer", "admin"]));
    fireEvent.click(btn("Nuevo proveedor"));
    expect(screen.queryByRole("button", { name: "Guardar nueva versión" })).toBeNull();
    fireEvent.click(btn("Cancelar"));
    expect(lead().value).toBe("7");
    expect(btn("Guardar nueva versión")).toBeTruthy();
  });

  it("of a new supplier are asked about before another one opens", async () => {
    const router = await start("/proveedores", ["viewer", "buyer", "admin"]);
    fireEvent.click(btn("Nuevo proveedor"));
    fireEvent.change(document.getElementById("sup-name")!, { target: { value: "Proveedor Sintético C" } });
    fireEvent.click(btn("Proveedor Sintético A"));
    await waitFor(() => expect(btn("Descartar cambios")).toBeTruthy());
    expect(router.state.location.search).toBe("");
  });

  it("are asked about where the question can be seen, with an untouched form open over them", async () => {
    await typed(await start("/proveedores?proveedor=s1", ["viewer", "buyer", "admin"]));
    fireEvent.click(btn("Nuevo proveedor"));
    fireEvent.click(btn("Proveedor Sintético B"));
    fireEvent.click(await screen.findByRole("button", { name: "Descartar cambios" }));      // found by role: not inside anything hidden
    await screen.findByText("Condiciones de Proveedor Sintético B");
    expect(document.getElementById("sup-name")).toBeNull();
  });
});

describe("what was begun for one supplier", () => {
  const admin = ["viewer", "buyer", "admin"];

  it("closes the form of a new supplier when another one opens", async () => {
    await start("/proveedores", admin);
    fireEvent.click(btn("Nuevo proveedor"));
    fireEvent.change(document.getElementById("sup-name")!, { target: { value: "Proveedor Sintético C" } });
    fireEvent.click(btn("Proveedor Sintético A"));
    fireEvent.click(await screen.findByRole("button", { name: "Descartar cambios" }));
    expect((await screen.findByText("Condiciones de Proveedor Sintético A")).closest("[hidden]")).toBeNull();
    expect(document.getElementById("sup-name")).toBeNull();
  });

  it("closes the edit form when the menu opens the list again", async () => {
    const router = await start("/proveedores?proveedor=s1", admin);
    fireEvent.click(await screen.findByRole("button", { name: "Editar proveedor" }));
    await act(async () => { void router.navigate("/proveedores"); });
    expect((btn("Nuevo proveedor") as HTMLButtonElement).disabled).toBe(false);
  });

  it("never offers to deactivate another supplier with a late answer", async () => {
    let late!: (v: DeactivationPreview) => void;
    const call = vi.spyOn(api, "deactivateSupplier").mockImplementation(() => new Promise((r) => { late = r; }));
    await start("/proveedores?proveedor=s1", admin);
    fireEvent.click(await screen.findByRole("button", { name: "Desactivar proveedor" }));
    fireEvent.click(btn("Proveedor Sintético B"));
    await screen.findByText("Condiciones de Proveedor Sintético B");
    await act(async () => late({ deactivated: false, open_proposal_lines: 4, lines: [] }));
    expect(document.querySelector("dialog[open]")).toBeNull();
    expect(call).toHaveBeenCalledTimes(1);
  });

  it("does not ask to deactivate behind an open form", async () => {
    vi.spyOn(api, "deactivateSupplier").mockResolvedValue({ deactivated: false, open_proposal_lines: 4, lines: [] });
    await start("/proveedores?proveedor=s1", admin);
    fireEvent.click(await screen.findByRole("button", { name: "Desactivar proveedor" }));
    fireEvent.click(btn("Editar proveedor"));
    await act(async () => {});
    expect(document.querySelector("dialog[open]")).toBeNull();
  });

  it.each(["success", "failure"])("a late %s of a save does not close the form of another supplier", async (end) => {
    let settle!: (ok: boolean) => void;
    vi.spyOn(api, "updateSupplier").mockImplementation(() => new Promise((res, rej) => { settle = (ok) => (ok ? res(suppliers[0]!) : rej(new ApiError(500, "x"))); }));
    await start("/proveedores?proveedor=s1", admin);
    fireEvent.click(await screen.findByRole("button", { name: "Editar proveedor" }));
    fireEvent.change(document.getElementById("sup-name")!, { target: { value: "Proveedor Sintético A2" } });
    fireEvent.submit(document.getElementById("sup-name")!.closest("form")!);
    fireEvent.click(btn("Proveedor Sintético B"));
    await screen.findByText("Condiciones de Proveedor Sintético B");
    fireEvent.click(btn("Editar proveedor"));
    fireEvent.change(document.getElementById("sup-name")!, { target: { value: "a medias" } });
    await act(async () => settle(end === "success"));
    expect((document.getElementById("sup-name") as HTMLInputElement).value).toBe("a medias");
    if (end === "failure") expect(screen.getByText(/No se guardaron los datos de Proveedor Sintético A2/)).toBeTruthy();
  });

  it("stays open when a filter of the table leaves it out and the whole list failed", async () => {
    vi.spyOn(api, "getSuppliers").mockRejectedValue(new ApiError(500, "x"));
    const router = await start("/proveedores?proveedor=s1");
    await waitFor(() => expect(lead().value).toBe("3"));
    fireEvent.change(lead(), { target: { value: "7" } });
    mockPages({ "/suppliers/page": listOf([suppliers[1]!]) });
    await act(async () => { void router.navigate("/proveedores?proveedor=s1&proveedores.estado=active"); });
    await waitFor(() => expect(screen.queryByRole("button", { name: "Proveedor Sintético A" })).toBeNull());
    expect(lead().value).toBe("7");
  });

  it("shows the new state after a deactivation that the filter hides, when the whole list failed", async () => {
    vi.spyOn(api, "getSuppliers").mockRejectedValue(new ApiError(500, "x"));
    vi.spyOn(api, "deactivateSupplier").mockImplementation(async (_id, confirm) => {
      if (confirm) mockPages({ "/suppliers/page": listOf([suppliers[1]!]) });
      return { deactivated: confirm, open_proposal_lines: 0, lines: [] };
    });
    await start("/proveedores?proveedor=s1&proveedores.estado=active", admin);
    fireEvent.click(await screen.findByRole("button", { name: "Desactivar proveedor" }));
    await waitFor(() => expect(document.querySelector("dialog[open]")).toBeTruthy());
    fireEvent.click([...document.querySelectorAll<HTMLButtonElement>("dialog[open] button")].at(-1)!);
    await waitFor(() => expect(screen.queryByRole("button", { name: "Proveedor Sintético A" })).toBeNull());
    expect((btn("Editar proveedor") as HTMLButtonElement).disabled).toBe(true);
  });
});

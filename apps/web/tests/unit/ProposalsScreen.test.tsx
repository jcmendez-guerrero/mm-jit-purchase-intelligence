// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, Proposal } from "../../src/api/client";
import { ProposalsScreen } from "../../src/features/proposals/ProposalsScreen";
import "../../src/i18n";
import { mockProposal, renderAt } from "./paged";
import { confirmAction } from "./confirm";

const proposal = (over: Partial<Proposal> = {}): Proposal => ({
  id: "p1", week: "2026-W45", status: "draft", version: 3, created_by: "buyer-1", last_edited_by: null, terms_version_ids: null, approval: null,
  supplier_groups: [
    { supplier_id: "s1", supplier_name: "Proveedor Sintético A", subtotal: "100.0000", discount: "5.0000", delivery_charge: "0.0000", total_cost: "95.0000", expected_delivery_date: "2026-11-12", minimum_status: "met", free_delivery: true },
  ],
  lines: [
    {
      id: "l1", sku: "SYN-001", product_name: "Producto Sintético", supplier_id: "s1", supplier_name: "Proveedor Sintético A", qty: 10,
      unit_cost_with_recargo: "10.0000", line_total: "100.0000", risk: "low", confidence: "high", manual_override: false, topup: false, constraints_applied: ["pack_multiple"],
      explanation: {
        policy: "forecast", forecast_eligible: true, service_level: "95", horizon_days: 14, expected_demand: 8, safety_stock: 2, order_up_to: 12, reorder_point: 5, need: 10, top_up: false,
        clinical_critical: false, position: { on_hand: 0, expiring: 0, usable: 0, inbound: 0, total: 0 },
        supplier: { chosen: "s1", reason: "lower_total_with_supplier_terms", alternatives: [], rejected: [] },
        cost: { unit: "10.0000", source: "manual", status: "ok" }, constraints: ["pack_multiple"],
        terms: { supplier_version: 2, override_version: 1, sources: { pack_multiple: "override", lead_time_days: "supplier" },
          conflicts: [{ field: "pack_multiple", erp_value: 6, local_value: 12, winner: "local" }], preferred: true, supplier_discount: "5.0000" },
      },
    },
  ],
  ...over,
});

beforeEach(() => {
  vi.spyOn(api, "getProposals").mockResolvedValue([{ id: "p1", week: "2026-W45", status: "draft", version: 3, created_by: "buyer-1", updated_at: "2026-11-05T10:00:00Z" }]);
  mockProposal(proposal());
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("ProposalsScreen", () => {
  it("lists the lines from the real shape and groups orders by supplier", async () => {
    renderAt(<ProposalsScreen userRoles={["viewer"]} />);
    expect(await screen.findByText("SYN-001")).toBeTruthy();
    expect(screen.getAllByText("Proveedor Sintético A").length).toBeGreaterThan(0);
    expect(screen.getByText("Envío gratuito", { exact: false })).toBeTruthy();
  });

  it("explains terms versions, value sources, ERP conflicts and the discount in Spanish", async () => {
    renderAt(<ProposalsScreen userRoles={["viewer"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "Ver justificación de SYN-001" }));
    expect(screen.getByText(/proveedor v2, excepción de producto 1/)).toBeTruthy();
    expect(screen.getByText(/Conflicto con el ERP/)).toBeTruthy();
    expect(screen.getByText(/Descuento del proveedor en el pedido/)).toBeTruthy();
    expect(screen.getByText("menor coste total con las condiciones del proveedor", { exact: false })).toBeTruthy();
  });

  it("says in Spanish that the supplier was chosen for a lower lead-time risk even though it costs a little more", async () => {
    const base = proposal();
    const line = base.lines[0]!;
    mockProposal({ ...base, lines: [{ ...line, explanation: { ...line.explanation, supplier: { ...line.explanation.supplier, reason: "lower_lead_time_risk" } } }] });
    renderAt(<ProposalsScreen userRoles={["viewer"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "Ver justificación de SYN-001" }));
    expect(screen.getByText("menor riesgo por plazo de entrega, aunque cueste algo más", { exact: false })).toBeTruthy();
    expect(screen.queryByText("menor coste total con las condiciones del proveedor", { exact: false })).toBeNull();
  });

  it("labels a line whose forecast rests on imported estimates, in the row and in the explanation, and not an ordinary one", async () => {
    const base = proposal();
    const line = base.lines[0]!;
    mockProposal({ ...base, lines: [{ ...line, explanation: { ...line.explanation, forecast_basis: "imported_estimates" } }] });
    const first = renderAt(<ProposalsScreen userRoles={["viewer"]} />);
    expect(await screen.findByText(/previsión con datos importados/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Ver justificación de SYN-001" }));
    expect(screen.getByText(/se apoya en datos importados/)).toBeTruthy();
    expect(screen.getByText(/La cantidad es la calculada/)).toBeTruthy();
    first.unmount();
    mockProposal({ ...base, lines: [{ ...line, explanation: { ...line.explanation, forecast_basis: "actual_demand" } }] });
    renderAt(<ProposalsScreen userRoles={["viewer"]} />);
    await screen.findByText("SYN-001");
    expect(screen.queryByText(/previsión con datos importados/)).toBeNull();
  });

  it("shows the forecast run and the imported dataset behind the proposal, or says there is none", async () => {
    mockProposal(proposal({ forecast_run_id: "abcdef12-0000-4000-8000-000000000000", dataset_version_id: "12345678-0000-4000-8000-000000000000" }));
    const first = renderAt(<ProposalsScreen userRoles={["viewer"]} />);
    expect((await screen.findByLabelText("Datos usados")).textContent).toContain("ejecución de previsión abcdef12 · conjunto de datos importados 12345678");
    first.unmount();
    mockProposal(proposal({ forecast_run_id: "abcdef12-0000-4000-8000-000000000000", dataset_version_id: null }));
    renderAt(<ProposalsScreen userRoles={["viewer"]} />);
    expect((await screen.findByLabelText("Datos usados")).textContent).toContain("sin datos importados (solo ventas reales del ERP)");
  });

  it("offers both the CSV and the Excel export of an approved proposal to a buyer (FR-010)", async () => {
    mockProposal(proposal({ status: "approved" }));
    renderAt(<ProposalsScreen userRoles={["viewer", "buyer"]} />);
    const csv = await screen.findByRole("link", { name: "Exportar CSV (formato es-ES)" });
    const xlsx = screen.getByRole("link", { name: "Exportar Excel" });
    expect(csv.getAttribute("href")).toBe("/api/proposals/p1/export?format=csv");
    expect(xlsx.getAttribute("href")).toBe("/api/proposals/p1/export?format=xlsx");
    expect(xlsx.hasAttribute("download")).toBe(true);
  });

  it("edits a quantity with the version on screen", async () => {
    const edit = vi.spyOn(api, "editProposalLine").mockResolvedValue(proposal());
    renderAt(<ProposalsScreen userRoles={["viewer", "buyer"]} />);
    const input = await screen.findByLabelText("Cantidad para Producto Sintético");
    fireEvent.change(input, { target: { value: "14" } });
    fireEvent.click(screen.getByRole("button", { name: "Guardar cantidad" }));
    await waitFor(() => expect(edit).toHaveBeenCalledWith("p1", "l1", 14, 3));
  });

  it("refuses a non-numeric quantity locally with a Spanish message", async () => {
    const edit = vi.spyOn(api, "editProposalLine");
    renderAt(<ProposalsScreen userRoles={["buyer"]} />);
    fireEvent.change(await screen.findByLabelText("Cantidad para Producto Sintético"), { target: { value: "1,5" } });
    fireEvent.click(screen.getByRole("button", { name: "Guardar cantidad" }));
    expect((await screen.findByRole("alert")).textContent).toContain("número entero");
    expect(edit).not.toHaveBeenCalled();
  });

  it("approves the version that was reviewed, only for approvers", async () => {
    mockProposal(proposal({ status: "submitted", version: 5 }));
    const approve = vi.spyOn(api, "approveProposal").mockResolvedValue({});
    const { unmount } = renderAt(<ProposalsScreen userRoles={["viewer", "admin"]} />);
    await screen.findByText("SYN-001");
    expect(screen.queryByRole("button", { name: /Aprobar propuesta/ })).toBeNull();
    unmount();
    renderAt(<ProposalsScreen userRoles={["viewer", "approver"]} />);
    fireEvent.click(await screen.findByRole("button", { name: /Aprobar propuesta/ }));
    confirmAction();
    await waitFor(() => expect(approve).toHaveBeenCalledWith("p1", 5));
  });

  it("shows a Spanish message when the proposal changed meanwhile and reloads", async () => {
    vi.spyOn(api, "submitProposal").mockRejectedValue(new ApiError(409, "version_conflict", 4));
    renderAt(<ProposalsScreen userRoles={["buyer"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "Enviar a aprobación" }));
    confirmAction();
    expect((await screen.findByRole("alert")).textContent).toContain("Otra persona ha modificado");
    await waitFor(() => expect(api.getProposal).toHaveBeenCalledTimes(2));
  });

  it("lets the buyer confirm the supplier order with the real quantities and costs (022, T092)", async () => {
    const approved = proposal({ status: "approved" });
    const { get } = mockProposal(approved);
    const send = vi.spyOn(api, "confirmSupplierOrder").mockRejectedValueOnce(new ApiError(409, "already_confirmed")).mockResolvedValue({});
    renderAt(<ProposalsScreen userRoles={["viewer", "buyer"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "Confirmar pedido a Proveedor Sintético A" }));
    const cost = (await screen.findByLabelText(/Coste por unidad con recargo de SYN-001/)) as HTMLInputElement;
    expect(cost.value).toBe("10");
    fireEvent.change(cost, { target: { value: "x" } });
    const confirm = screen.getByRole("button", { name: "Confirmar pedido" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    fireEvent.change(cost, { target: { value: "9,75" } });
    fireEvent.change(screen.getByLabelText(/Cantidad pedida de SYN-001/), { target: { value: "8" } });
    fireEvent.click(confirm);
    confirmAction();
    expect(await screen.findByText(/ya está confirmado/)).toBeTruthy();
    expect((screen.getByLabelText(/Cantidad pedida de SYN-001/) as HTMLInputElement).value).toBe("8"); // what was typed stays
    expect(get).toHaveBeenLastCalledWith("p1", "all");                                     // the form needs every line of the supplier
    get.mockResolvedValue(proposal({ status: "approved", supplier_groups: [{ ...approved.supplier_groups[0]!, confirmed_at: "2026-11-09T10:00:00Z" }] }));
    fireEvent.click(screen.getByRole("button", { name: "Confirmar pedido" }));
    confirmAction();
    expect(await screen.findByText("Pedido confirmado el 09/11/2026")).toBeTruthy();
    expect(send).toHaveBeenLastCalledWith("p1", "s1", [{ line_id: "l1", qty: 8, cost_with_recargo: "9.75" }]);
    expect(screen.queryByRole("button", { name: /Confirmar pedido/ })).toBeNull();
  });

  it("offers the supplier order only to a buyer and only once approved (022, T092)", async () => {
    renderAt(<ProposalsScreen userRoles={["viewer", "buyer"]} />);
    await screen.findByText("SYN-001");
    expect(screen.queryByRole("button", { name: /Confirmar pedido/ })).toBeNull();
    cleanup();
    mockProposal(proposal({ status: "approved" }));
    renderAt(<ProposalsScreen userRoles={["viewer", "approver"]} />);
    await screen.findByText("SYN-001");
    expect(screen.queryByRole("button", { name: /Confirmar pedido/ })).toBeNull();
  });
});

describe("lines in pages, one tab per supplier (feature 023)", () => {
  const two = () => {
    const base = proposal();
    const line = base.lines[0]!;
    return proposal({
      total_cost: "152.5000",
      supplier_groups: [base.supplier_groups[0]!, { ...base.supplier_groups[0]!, supplier_id: "s2", supplier_name: "Proveedor Sintético B", subtotal: "57.5000", discount: "0.0000", total_cost: "57.5000", minimum_status: "shortfall", free_delivery: false }],
      lines: [line, { ...line, id: "l2", sku: "SYN-0010", product_name: "Producto Dos", supplier_id: "s2", supplier_name: "Proveedor Sintético B" }, { ...line, id: "l3", sku: "SYN-003", product_name: "Producto Tres", supplier_id: "s2", supplier_name: "Proveedor Sintético B" }],
    });
  };

  it("opens a supplier's tab: its count, its conditions and only its lines, asked for to the service", async () => {
    const { pages } = mockProposal(two());
    renderAt(<ProposalsScreen userRoles={["viewer"]} />);
    expect((await screen.findByRole("tab", { name: /Todas las líneas/ })).textContent).toBe("Todas las líneas3");
    fireEvent.click(await screen.findByRole("tab", { name: /Proveedor Sintético B/ }));
    await waitFor(() => expect(pages).toHaveBeenLastCalledWith("/proposals/p1/lines", expect.objectContaining({ supplier_id: "s2", page: 1 })));
    await waitFor(() => expect(screen.queryByText("SYN-001")).toBeNull());
    expect(screen.getByRole("tab", { selected: true }).textContent).toBe("Proveedor Sintético B2");
    expect(screen.getByRole("article", { name: "Total del pedido" }).textContent).toMatch(/57,50\s*€.*No alcanza el pedido mínimo/);
  });

  it("keeps the total of the whole proposal, as the service adds it up, whatever the tab", async () => {
    mockProposal(two());
    renderAt(<ProposalsScreen userRoles={["viewer"]} />, "/propuestas?proveedor=s2");
    expect((await screen.findByText("Total de la propuesta")).parentElement!.textContent).toMatch(/152,50\s*€/);
  });

  it("asks for the lines again after a quantity is saved", async () => {
    const { pages } = mockProposal(two());
    vi.spyOn(api, "editProposalLine").mockResolvedValue(two());
    renderAt(<ProposalsScreen userRoles={["viewer", "buyer"]} />);
    fireEvent.change(await screen.findByLabelText("Cantidad para Producto Dos"), { target: { value: "14" } });
    pages.mockClear();
    fireEvent.click(screen.getByRole("button", { name: "Guardar cantidad" }));
    await waitFor(() => expect(pages).toHaveBeenCalledTimes(1));
    expect((screen.getByLabelText("Cantidad para Producto Dos") as HTMLInputElement).value).toBe("10");
  });

  it("shows only the exact product when arriving from it, without tabs", async () => {
    const list = two();
    list.lines[0] = { ...list.lines[0]!, sku: "SYN-00100" };                       // its SKU contains the one asked for
    const { pages } = mockProposal(list);
    renderAt(<ProposalsScreen userRoles={["viewer"]} skuFilter="SYN-0010" />);
    expect(await screen.findByText("Producto Dos")).toBeTruthy();
    expect(pages).toHaveBeenLastCalledWith("/proposals/p1/lines", expect.objectContaining({ sku: "SYN-0010" }));
    expect(screen.queryByText("SYN-00100")).toBeNull();
    expect(screen.getByText("Mostrando solo las líneas del producto SYN-0010.")).toBeTruthy();
    expect(screen.queryByRole("tab")).toBeNull();
  });

  it("keeps a half-typed supplier order when another supplier is opened (T092)", async () => {
    mockProposal({ ...two(), status: "approved" });
    renderAt(<ProposalsScreen userRoles={["viewer", "buyer"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "Confirmar pedido a Proveedor Sintético A" }));
    fireEvent.change(await screen.findByLabelText(/Cantidad pedida de SYN-001/), { target: { value: "8" } });
    fireEvent.click(await screen.findByRole("tab", { name: /Proveedor Sintético B/ }));
    await waitFor(() => expect(screen.getByRole("tab", { selected: true }).textContent).toContain("Proveedor Sintético B"));
    expect((screen.getByLabelText(/Cantidad pedida de SYN-001/) as HTMLInputElement).value).toBe("8");
  });

  it("opens the proposal of the address, and says so when it no longer exists (T109)", async () => {
    vi.spyOn(api, "getProposals").mockResolvedValue(["p2", "p1"].map((id) => ({ id, week: "2026-W45", status: "draft", version: 3, created_by: "buyer-1", updated_at: "2026-11-05T10:00:00Z" })));
    const { get } = mockProposal(two());
    const first = renderAt(<ProposalsScreen userRoles={["viewer"]} />, "/propuestas?propuesta=p1&proveedor=s2");
    await waitFor(() => expect(get).toHaveBeenCalledWith("p1"));
    expect((await screen.findByRole("tab", { selected: true })).textContent).toContain("Proveedor Sintético B");
    first.unmount();
    get.mockClear();
    renderAt(<ProposalsScreen userRoles={["viewer"]} />, "/propuestas?propuesta=vieja&proveedor=s2");
    await waitFor(() => expect(get).toHaveBeenCalledWith("p2"));
    expect(screen.getAllByRole("note").some((n) => n.textContent?.includes("propuesta"))).toBe(true);
  });
});

describe("the address says which proposal is open (T120)", () => {
  const two = [{ id: "p1", week: "2026-W45" }, { id: "p2", week: "2026-W44" }].map((p) => ({ ...p, status: "draft" as const, version: 1, created_by: "buyer-1", updated_at: "2026-11-05T10:00:00Z" }));

  it("follows a change of the address and ignores a late answer", async () => {
    vi.spyOn(api, "getProposals").mockResolvedValue(two);
    const waiting: Record<string, (p: Proposal) => void> = {};
    vi.spyOn(api, "getProposal").mockImplementation((id) => new Promise((resolve) => { waiting[id] = resolve; }));
    const router = createMemoryRouter([{ path: "/propuestas", element: <ProposalsScreen userRoles={["viewer"]} /> }], { initialEntries: ["/propuestas?propuesta=p2"] });
    render(<RouterProvider router={router} />);
    await waitFor(() => expect(waiting.p2).toBeTruthy());
    await act(() => router.navigate("/propuestas"));                 // the menu: no proposal named, so the newest
    await waitFor(() => expect(waiting.p1).toBeTruthy());
    await act(async () => waiting.p1!(proposal({ id: "p1", week: "2026-W45" })));
    await act(async () => waiting.p2!(proposal({ id: "p2", week: "2026-W44" })));
    expect(screen.getByRole("button", { name: /2026-W45/ }).getAttribute("aria-pressed")).toBe("true");
    expect(router.state.location.search).toBe("?propuesta=p1");
  });
});

it("does not offer another supplier's order while one is being recorded (T114)", async () => {
  const base = proposal();
  const other = { ...base.supplier_groups[0]!, supplier_id: "s2", supplier_name: "Proveedor Sintético B" };
  mockProposal(proposal({ status: "approved", supplier_groups: [...base.supplier_groups, other], lines: [...base.lines, { ...base.lines[0]!, id: "l2", sku: "SYN-002", supplier_id: "s2", supplier_name: "Proveedor Sintético B" }] }));
  renderAt(<ProposalsScreen userRoles={["buyer"]} />);
  const open = { name: /Proveedor Sintético B/ };
  const mine = (await screen.findAllByRole("button", { name: /Proveedor Sintético A/ }))[0]!;
  expect(screen.getAllByRole("button", open).length).toBe(1);
  fireEvent.click(mine);
  await waitFor(() => expect(screen.queryAllByRole("button", open)).toHaveLength(0));
});

it("keeps the other half-typed quantities when one line is saved, and the typed one when the save fails", async () => {
  const base = proposal();
  mockProposal(proposal({ lines: [...base.lines, { ...base.lines[0]!, id: "l2", sku: "SYN-002", product_name: "Producto sintético 2" }] }));
  const save = vi.spyOn(api, "editProposalLine").mockRejectedValueOnce(new Error("sin conexión")).mockResolvedValue(base);
  renderAt(<ProposalsScreen userRoles={["buyer"]} />);
  const boxes = (await screen.findAllByRole("textbox")) as HTMLInputElement[];
  fireEvent.change(boxes[0]!, { target: { value: "77" } });
  fireEvent.change(boxes[1]!, { target: { value: "88" } });
  const values = () => (screen.getAllByRole("textbox") as HTMLInputElement[]).map((b) => b.value);
  fireEvent.click(screen.getAllByRole("button", { name: "Guardar cantidad" })[0]!);
  await screen.findByRole("alert");
  expect(values()).toEqual(["77", "88"]);
  fireEvent.click(screen.getAllByRole("button", { name: "Guardar cantidad" })[0]!);
  await waitFor(() => expect(values()[0]).not.toBe("77"));
  expect(save).toHaveBeenCalledTimes(2);
  expect(values()[1]).toBe("88");
});

describe("half-typed quantities in the app", () => {
  const start = async () => {
    const router = createMemoryRouter([{ path: "/propuestas", element: <ProposalsScreen userRoles={["buyer"]} /> }], { initialEntries: ["/propuestas?propuesta=p1"] });
    render(<RouterProvider router={router} />);
    fireEvent.change(await screen.findByLabelText(/Cantidad para/), { target: { value: "77" } });
    return router;
  };
  const box = () => screen.getByLabelText(/Cantidad para/) as HTMLInputElement;

  it("are asked about once when the menu opens the proposals again, and then discarded", async () => {
    const router = await start();
    await act(async () => { void router.navigate("/propuestas"); });
    fireEvent.click(screen.getByRole("button", { name: "Descartar cambios" }));
    await waitFor(() => expect(router.state.location.search).toBe("?propuesta=p1"));
    await waitFor(() => expect(box().value).toBe("10"));
    expect(screen.queryByRole("button", { name: "Descartar cambios" })).toBeNull();
  });

  it("stay when both the save and the reload after it fail", async () => {
    await start();
    vi.spyOn(api, "editProposalLine").mockRejectedValue(new Error("sin conexión"));
    const reads = vi.spyOn(api, "getProposals").mockRejectedValueOnce(new Error("sin conexión"));
    fireEvent.click(screen.getByRole("button", { name: "Guardar cantidad" }));
    await screen.findByRole("alert");
    expect(reads).toHaveBeenCalled();
    expect(box().value).toBe("77");
    fireEvent.click(screen.getByRole("button", { name: /Reintentar/ }));
    await act(async () => {});
    expect(box().value).toBe("77");
  });

  it("reads the proposal again on retry when only that failed after a save, so the next save uses its new version", async () => {
    await start();
    const save = vi.spyOn(api, "editProposalLine").mockResolvedValue(proposal({ version: 4 }));
    const read = vi.spyOn(api, "getProposal").mockRejectedValueOnce(new Error("sin conexión")).mockResolvedValue(proposal({ version: 4 }));
    fireEvent.click(screen.getByRole("button", { name: "Guardar cantidad" }));
    fireEvent.click(await screen.findByRole("button", { name: /Reintentar/ }));
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
    expect(read).toHaveBeenCalledTimes(3);                         // on opening, after the save, on retry
    fireEvent.change(box(), { target: { value: "78" } });
    fireEvent.click(screen.getByRole("button", { name: "Guardar cantidad" }));
    await waitFor(() => expect(save).toHaveBeenCalledTimes(2));
    expect(save.mock.calls.map((c) => c[3])).toEqual([3, 4]);
  });
});

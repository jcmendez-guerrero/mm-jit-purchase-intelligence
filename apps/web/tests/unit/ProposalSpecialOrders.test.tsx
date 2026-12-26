// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, Proposal, ProposalLine } from "../../src/api/client";
import { AttentionList } from "../../src/features/orders/AttentionList";
import { ProposalLineExplanation } from "../../src/features/proposals/ProposalLineExplanation";
import { ProposalsScreen } from "../../src/features/proposals/ProposalsScreen";
import "../../src/i18n";
import { mockProposal, renderAt } from "./paged";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const ORDERS = [{ order_id: "aaaa1111-0000-4000-8000-000000000000", qty: 2, registered_at: "2026-11-02T10:00:00Z" }, { order_id: "bbbb2222-0000-4000-8000-000000000000", qty: 1, registered_at: "2026-11-03T10:00:00Z" }];
const line = (): ProposalLine => ({
  id: "l1", sku: "SYN-001", product_name: "Producto Sintético", supplier_id: "s1", supplier_name: "Proveedor A", qty: 12, special_order_qty: 3,
  unit_cost_with_recargo: "10.0000", line_total: "120.0000", risk: "low", confidence: "high", manual_override: false, topup: false, constraints_applied: [],
  explanation: {
    policy: "forecast", forecast_eligible: true, service_level: "95", horizon_days: 14, expected_demand: 8, safety_stock: 2, order_up_to: 12, reorder_point: 5, need: 10, top_up: false,
    clinical_critical: false, position: { on_hand: 0, expiring: 0, usable: 0, inbound: 0, total: 0 },
    supplier: { chosen: "s1", reason: "lowest_cost", alternatives: [], rejected: [] }, cost: { unit: "10.0000", source: "manual", status: "ok" }, constraints: [],
    special_qty: 3, special_orders: ORDERS,
  },
} as ProposalLine);
const proposal = (over: Partial<Proposal> = {}): Proposal => ({
  id: "p1", week: "2026-W45", status: "draft", version: 3, created_by: "buyer-1", last_edited_by: null, terms_version_ids: null, approval: null,
  supplier_groups: [{ supplier_id: "s1", supplier_name: "Proveedor A", subtotal: "120.0000", discount: "0.0000", delivery_charge: "0.0000", total_cost: "120.0000",
    expected_delivery_date: "2026-11-12", minimum_status: "met", free_delivery: true }],
  lines: [line()], ...over,
});

describe("special orders in the purchase proposal (feature 022, US4)", () => {
  it("lists the orders and quantities behind a line", () => {
    render(<MemoryRouter><ProposalLineExplanation line={line()} canOpenOrders /></MemoryRouter>);
    const list = screen.getByRole("list", { name: "Pedidos de clientes en esta línea" });
    expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["Pedido del 02/11/2026 · SYN-001: 2 uds.", "Pedido del 03/11/2026 · SYN-001: 1 uds."]);
    expect(within(list).getAllByRole("link")[0]!.getAttribute("href")).toBe(`/pedidos?pedido=${ORDERS[0]!.order_id}`);
  });

  it("warns which orders a reduction leaves uncovered", async () => {
    vi.spyOn(api, "getProposals").mockResolvedValue([{ id: "p1", week: "2026-W45", status: "draft", version: 3, created_by: "buyer-1", updated_at: "2026-11-05T10:00:00Z" }]);
    mockProposal(proposal());
    vi.spyOn(api, "editProposalLine").mockResolvedValue(proposal({ uncovered_special_orders: ORDERS.slice(1) }));
    renderAt(<ProposalsScreen userRoles={["viewer", "buyer"]} />);
    fireEvent.change(await screen.findByLabelText("Cantidad para Producto Sintético"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Guardar cantidad" }));
    expect((await screen.findByText(/ya no cubre todos los pedidos/)).textContent).toContain("Pedido del 03/11/2026 · SYN-001: 1 uds.");
  });

  it("shows the attention list with its reasons and opens an order", async () => {
    vi.spyOn(api, "getOrderAttention").mockResolvedValue({ lines: [
      { order_id: "o1", line_id: "x1", sku: null, qty: 1, reason: "pending_link" },
      { order_id: "o2", line_id: "x2", sku: "SYN-003", product_name: "Champú sintético", qty: 3, reason: "no_supplier_or_cost" },
      { order_id: "o3", line_id: "x3", sku: "SYN-004", qty: 2, reason: "no_customer" },
    ] });
    const open = vi.fn();
    render(<AttentionList onOpen={open} changes={0} />);
    fireEvent.click(await screen.findByRole("button", { name: /SYN-003 · Champú sintético · 3 uds\. · Sin proveedor o sin coste/ }));
    expect(screen.getByText(/estas unidades no tienen cliente/)).toBeTruthy();
    expect(screen.getByText(/Sin SKU: hay que vincular el producto/)).toBeTruthy();
    expect(open).toHaveBeenCalledWith("o2");
  });
});

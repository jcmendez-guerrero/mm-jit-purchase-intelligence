// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  api,
  ApiError,
  SpecialOrder,
  SpecialOrderSummary,
} from "../../src/api/client";
import { OrdersScreen } from "../../src/features/orders/OrdersScreen";
import "../../src/i18n";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const SUMMARY: SpecialOrderSummary = {
  id: "o1",
  version: 1,
  registered_at: "2026-11-02T10:00:00Z",
  date_needed: "2026-11-05",
  customer_name: "Ana Sintética",
  customer_state: "active",
  closed_at: null,
  overdue: true,
  waiting_for_collection: true,
  days_waiting: 3,
  lines: [
    {
      id: "l1",
      sku: "SYN-1",
      product_name: "Pienso sintético",
      description: null,
      qty: 2,
      state: "received",
    },
  ],
};
const ORDER: SpecialOrder = {
  id: "o1",
  version: 1,
  registered_by: "shop-1",
  registered_at: "2026-11-02T10:00:00Z",
  date_needed: "2026-11-05",
  customer_ref: 501,
  customer_name: "Ana Sintética",
  customer_state: "active",
  closed_at: null,
  lines: [
    {
      id: "l1",
      sku: "SYN-1",
      description: null,
      qty: 2,
      state: "received",
      ordered_qty: 2,
      received_qty: 2,
      handed_over_qty: 0,
      flags: [],
    },
  ],
};

describe("OrdersScreen", () => {
  it("lists orders, highlights overdue and waiting ones, and filters by state", async () => {
    const list = vi
      .spyOn(api, "getSpecialOrders")
      .mockResolvedValue({ orders: [SUMMARY], total: 1, page: 1 });
    render(<OrdersScreen userRoles={["shop"]} />);
    const table = await screen.findByRole("table", {
      name: "Pedidos registrados",
    });
    const row = within(table)
      .getByText(/SYN-1 · Pienso sintético × 2/)
      .closest("tr")!;
    expect(row.className).toContain("mmi-row--warning");
    expect(within(row).getByText(/retrasado/)).toBeTruthy();
    expect(
      within(row).getByText(/esperando recogida desde hace 3 días/),
    ).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Estado"), {
      target: { value: "received" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Filtrar" }));
    await vi.waitFor(() =>
      expect(list).toHaveBeenLastCalledWith({ state: "received", q: "" }),
    );
  });

  it("shows the empty state", async () => {
    vi.spyOn(api, "getSpecialOrders").mockResolvedValue({
      orders: [],
      total: 0,
      page: 1,
    });
    render(<OrdersScreen userRoles={["shop"]} />);
    expect(
      await screen.findByText("No hay pedidos con estos filtros."),
    ).toBeTruthy();
  });

  it("hands a line over after confirmation", async () => {
    vi.spyOn(api, "getSpecialOrders").mockResolvedValue({
      orders: [SUMMARY],
      total: 1,
      page: 1,
    });
    vi.spyOn(api, "getSpecialOrder").mockResolvedValue(ORDER);
    const action = vi.spyOn(api, "specialOrderAction").mockResolvedValue({
      ...ORDER,
      closed_at: "2026-11-09T10:00:00Z",
      lines: [{ ...ORDER.lines[0]!, state: "handed_over" }],
    });
    render(<OrdersScreen userRoles={["shop"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "Ver pedido" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Entregar al cliente" }),
    );
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Entregar al cliente" }),
    );
    await vi.waitFor(() =>
      expect(action).toHaveBeenCalledWith("o1", {
        line: "l1",
        step: "handed-over",
      }),
    );
  });

  it("asks again before cancelling lines already ordered", async () => {
    vi.spyOn(api, "getSpecialOrders").mockResolvedValue({
      orders: [SUMMARY],
      total: 1,
      page: 1,
    });
    vi.spyOn(api, "getSpecialOrder").mockResolvedValue(ORDER);
    const action = vi
      .spyOn(api, "specialOrderAction")
      .mockRejectedValueOnce(new ApiError(409, "special_order_already_ordered"))
      .mockResolvedValue(ORDER);
    render(<OrdersScreen userRoles={["shop"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "Ver pedido" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Cancelar pedido" }),
    );
    fireEvent.click(
      within(await screen.findByRole("dialog")).getByRole("button", {
        name: "Cancelar pedido",
      }),
    );
    expect(await screen.findByText(/ya se pidieron al proveedor/)).toBeTruthy();
    fireEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "Cancelar pedido",
      }),
    );
    await vi.waitFor(() =>
      expect(action).toHaveBeenLastCalledWith("o1", "cancel", {
        version: 1,
        confirm: true,
      }),
    );
  });
});

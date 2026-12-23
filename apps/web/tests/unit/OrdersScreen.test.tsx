// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  api,
  ApiError,
  SpecialOrder,
  SpecialOrderSummary,
} from "../../src/api/client";
import { OrdersScreen } from "../../src/features/orders/OrdersScreen";
import "../../src/i18n";

beforeEach(() => {
  vi.spyOn(api, "getCustomersStatus").mockResolvedValue({ enabled: true });
  vi.spyOn(api, "getOrderAttention").mockResolvedValue({ lines: [] });
});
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
      expect(list).toHaveBeenLastCalledWith({
        state: "received",
        q: "",
        page: 1,
      }),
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

  const open = async (order: SpecialOrder, roles = ["shop"]) => {
    vi.spyOn(api, "getSpecialOrders").mockResolvedValue({
      orders: [SUMMARY],
      total: 1,
      page: 1,
    });
    const get = vi.spyOn(api, "getSpecialOrder").mockResolvedValue(order);
    render(<OrdersScreen userRoles={roles} openId="o1" />); // as when arriving from a proposal line (T086)
    await screen.findByText("Pedido del 02/11/2026");
    return get;
  };
  const PENDING: SpecialOrder = {
    ...ORDER,
    customer_ref: null,
    customer_name: null,
    customer_state: "none",
    lines: [
      {
        ...ORDER.lines[0]!,
        product_name: "Pienso sintético",
        state: "pending",
        flags: ["product_inactive"],
      },
    ],
  };

  it("pages the list with its total (T075)", async () => {
    const list = vi
      .spyOn(api, "getSpecialOrders")
      .mockResolvedValue({ orders: [SUMMARY], total: 51, page: 1 });
    render(<OrdersScreen userRoles={["shop"]} />);
    expect(
      await screen.findByText(/Página 1 de 2 · 51 pedidos/),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Siguiente" }));
    await vi.waitFor(() =>
      expect(list).toHaveBeenLastCalledWith({ state: "", q: "", page: 2 }),
    );
  });

  it("says why an order shows no customer (T086)", async () => {
    vi.spyOn(api, "getSpecialOrders").mockResolvedValue({
      orders: [
        { ...SUMMARY, customer_name: null, customer_state: "none" },
        {
          ...SUMMARY,
          id: "o2",
          customer_name: null,
          customer_state: "blocked",
        },
      ],
      total: 2,
      page: 1,
    });
    render(<OrdersScreen userRoles={["shop"]} />);
    expect(
      await screen.findByRole("cell", { name: "Sin cliente" }),
    ).toBeTruthy();
    expect(screen.getByRole("cell", { name: "Datos bloqueados" })).toBeTruthy();
  });

  it("edits the quantity and links a customer, sending only the changes (T073)", async () => {
    await open(PENDING);
    expect(screen.getByText(/Pendiente · producto inactivo/)).toBeTruthy();
    vi.spyOn(api, "searchCustomers").mockResolvedValue({
      matches: [
        {
          customer_ref: 501,
          name: "Ana Sintética",
          phone_masked: null,
          email_masked: null,
        },
      ],
    });
    const edit = vi
      .spyOn(api, "editSpecialOrder")
      .mockResolvedValue({ ...ORDER, version: 2 });
    fireEvent.click(
      screen.getByRole("button", { name: "Cambiar cantidades, fecha o cliente" }),
    );
    const save = screen.getByRole("button", { name: "Guardar cambios" });
    expect((save as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Cantidad de Pienso sintético"), {
      target: { value: "5" },
    });
    const picker = within(
      (
        await vi.waitFor(() => {
          const el = document.querySelector("#edit-q");
          if (!el) throw new Error("not yet");
          return el;
        })
      ).closest("fieldset")!,
    );
    fireEvent.change(picker.getByLabelText("Buscar cliente en Siweb"), {
      target: { value: "ana" },
    });
    fireEvent.click(picker.getByRole("button", { name: "Buscar cliente" }));
    fireEvent.click(
      await picker.findByRole("button", { name: "Elegir Ana Sintética" }),
    );
    fireEvent.click(save);
    await vi.waitFor(() =>
      expect(edit).toHaveBeenCalledWith("o1", {
        version: 1,
        quantities: { l1: 5 },
        customer_ref: 501,
      }),
    );
  });

  it("offers to reload an order somebody else changed (T073)", async () => {
    const get = await open(PENDING);
    vi.spyOn(api, "editSpecialOrder").mockRejectedValue(
      new ApiError(409, "special_order_conflict"),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Cambiar cantidades, fecha o cliente" }),
    );
    fireEvent.change(screen.getByLabelText("Cantidad de Pienso sintético"), {
      target: { value: "5" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Guardar cambios" }));
    get.mockResolvedValue({ ...PENDING, version: 4 });
    fireEvent.click(
      await screen.findByRole("button", { name: "Recargar pedido" }),
    );
    await vi.waitFor(() =>
      expect(
        screen.queryByRole("button", { name: "Recargar pedido" }),
      ).toBeNull(),
    );
    expect(get).toHaveBeenCalledTimes(2);
  });

  it("shows phone and e-mail only on request, and forgets them (T081)", async () => {
    await open(ORDER);
    const contact = vi.spyOn(api, "getCustomerContact").mockResolvedValue({
      customer_ref: 501,
      name: "Ana Sintética",
      phone: "600000001",
      email: null,
    });
    expect(contact).not.toHaveBeenCalled();
    fireEvent.click(
      screen.getByRole("button", { name: "Ver teléfono y correo" }),
    );
    expect(await screen.findByText("600000001")).toBeTruthy();
    fireEvent.click(
      screen.getByRole("button", { name: "Ocultar teléfono y correo" }),
    );
    expect(screen.queryByText("600000001")).toBeNull();
  });

  it("reloads the order when Siweb no longer has the customer (T078)", async () => {
    const get = await open(ORDER);
    vi.spyOn(api, "getCustomerContact").mockRejectedValue(
      new ApiError(404, "unknown_customer"),
    );
    get.mockResolvedValue({ ...ORDER, customer_state: "needs_review" });
    fireEvent.click(
      screen.getByRole("button", { name: "Ver teléfono y correo" }),
    );
    expect(
      await screen.findByText(/El cliente ya no existe en Siweb/),
    ).toBeTruthy();
  });

  it("opens blocked data for an admin with a reason only (T079)", async () => {
    const blocked: SpecialOrder = {
      ...ORDER,
      customer_ref: null,
      customer_name: null,
      customer_state: "blocked",
      closed_at: "2026-11-09T10:00:00Z",
    };
    const view = vi
      .spyOn(api, "getBlockedCustomer")
      .mockResolvedValue({ customer_ref: 501, customer_name: "Ana Sintética" });
    await open(blocked, ["shop"]);
    expect(
      screen.queryByRole("button", { name: "Ver datos bloqueados" }),
    ).toBeNull();
    cleanup();
    await open(blocked, ["viewer", "admin"]);
    const show = screen.getByRole("button", { name: "Ver datos bloqueados" });
    expect((show as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(
      screen.getByLabelText("Motivo para ver los datos bloqueados"),
      { target: { value: "legal_claim" } },
    );
    fireEvent.click(show);
    expect(
      await screen.findByText("Cliente: Ana Sintética · referencia 501"),
    ).toBeTruthy();
    expect(view).toHaveBeenCalledWith("o1", "legal_claim");
  });
});

// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  screen,
  within,
} from "@testing-library/react";
import { useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  api,
  ApiError,
  SpecialOrder,
  SpecialOrderSummary,
} from "../../src/api/client";
import { OrdersScreen } from "../../src/features/orders/OrdersScreen";
import "../../src/i18n";
import { mockPages, pageInfo, renderAt } from "./paged";

const mockOrders = (orders: SpecialOrderSummary[], total = orders.length) =>
  mockPages({ "/special-orders": (q) => ({ orders, page_info: pageInfo(q, total) }) });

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
    const list = mockOrders([SUMMARY]);
    renderAt(<OrdersScreen userRoles={["shop"]} />);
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
    await vi.waitFor(() =>
      expect(list).toHaveBeenLastCalledWith("/special-orders", expect.objectContaining({ state: "received", page: 1 })),
    );
  });

  it("asks the service for the search text and keeps it out of the address and the browser storage (023, FR-028)", async () => {
    const list = mockOrders([SUMMARY]);
    let address = "";
    const Address = () => {
      address = useLocation().search;
      return null;
    };
    renderAt(<><OrdersScreen userRoles={["shop"]} /><Address /></>);
    fireEvent.change(await screen.findByRole("searchbox", { name: "Buscar en Pedidos registrados" }), { target: { value: "Ana Sint" } });
    await vi.waitFor(() => expect(list).toHaveBeenLastCalledWith("/special-orders", expect.objectContaining({ q: "Ana Sint" })));
    fireEvent.change(screen.getByLabelText("Estado"), { target: { value: "received" } });
    await vi.waitFor(() => expect(address).toBe("?estado=received"));
    expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toContain("Ana");
  });

  it("shows the empty state", async () => {
    mockOrders([]);
    renderAt(<OrdersScreen userRoles={["shop"]} />);
    expect(
      await screen.findByText("No hay pedidos con estos filtros."),
    ).toBeTruthy();
  });

  it("hands a line over after confirmation", async () => {
    mockOrders([SUMMARY]);
    vi.spyOn(api, "getSpecialOrder").mockResolvedValue(ORDER);
    const action = vi.spyOn(api, "specialOrderAction").mockResolvedValue({
      ...ORDER,
      closed_at: "2026-11-09T10:00:00Z",
      lines: [{ ...ORDER.lines[0]!, state: "handed_over" }],
    });
    renderAt(<OrdersScreen userRoles={["shop"]} />);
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
    mockOrders([SUMMARY]);
    vi.spyOn(api, "getSpecialOrder").mockResolvedValue(ORDER);
    const action = vi
      .spyOn(api, "specialOrderAction")
      .mockRejectedValueOnce(new ApiError(409, "special_order_already_ordered"))
      .mockResolvedValue(ORDER);
    renderAt(<OrdersScreen userRoles={["shop"]} />);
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
    mockOrders([SUMMARY]);
    const get = vi.spyOn(api, "getSpecialOrder").mockResolvedValue(order);
    renderAt(<OrdersScreen userRoles={roles} openId="o1" />); // as when arriving from a proposal line (T086)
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
    const list = mockOrders([SUMMARY], 51);
    renderAt(<OrdersScreen userRoles={["shop"]} />);
    expect(
      await screen.findByText("Filas: 51"),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Siguiente" }));
    await vi.waitFor(() =>
      expect(list).toHaveBeenLastCalledWith("/special-orders", expect.objectContaining({ page: 2 })),
    );
  });

  it("says why an order shows no customer (T086)", async () => {
    mockOrders([
        { ...SUMMARY, customer_name: null, customer_state: "none" },
        {
          ...SUMMARY,
          id: "o2",
          customer_name: null,
          customer_state: "blocked",
        },
      ]);
    renderAt(<OrdersScreen userRoles={["shop"]} />);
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

  it("clears the date needed and reads the buyer's list again (T104, T105)", async () => {
    await open(PENDING, ["buyer"]);
    const attention = vi.spyOn(api, "getOrderAttention");
    const before = attention.mock.calls.length;
    const edit = vi
      .spyOn(api, "editSpecialOrder")
      .mockResolvedValue({ ...ORDER, version: 2, date_needed: null });
    fireEvent.click(
      screen.getByRole("button", { name: "Cambiar cantidades, fecha o cliente" }),
    );
    fireEvent.change(
      screen.getByLabelText("Fecha en que lo necesita (opcional)", {
        selector: "#edit-date",
      }),
      { target: { value: "" } },
    );
    fireEvent.click(screen.getByRole("button", { name: "Guardar cambios" }));
    await vi.waitFor(() =>
      expect(edit).toHaveBeenCalledWith("o1", { version: 1, date_needed: null }),
    );
    await vi.waitFor(() =>
      expect(attention.mock.calls.length).toBe(before + 1),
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

  it("receives part of a line, never more than what is on its way (T094)", async () => {
    const partly = {
      ...PENDING,
      lines: [
        { ...PENDING.lines[0]!, qty: 10, ordered_qty: 4, received_qty: 0 },
      ],
    };
    await open(partly);
    const action = vi.spyOn(api, "specialOrderAction").mockResolvedValue({
      ...partly,
      lines: [{ ...partly.lines[0]!, received_qty: 3 }],
    });
    const input = screen.getByLabelText("Unidades recibidas (máximo 4)");
    const mark = screen.getByRole("button", { name: "Marcar recibido" });
    fireEvent.change(input, { target: { value: "5" } });
    expect((mark as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(input, { target: { value: "3" } });
    fireEvent.click(mark);
    await vi.waitFor(() =>
      expect(action).toHaveBeenCalledWith(
        "o1",
        { line: "l1", step: "received" },
        { qty: 3 },
      ),
    );
    const left = await screen.findByLabelText("Unidades recibidas (máximo 1)");
    expect((left as HTMLInputElement).value).toBe("1");
  });

  it("replaces a wrongly linked customer (T095)", async () => {
    await open(ORDER);
    vi.spyOn(api, "searchCustomers").mockResolvedValue({
      matches: [
        {
          customer_ref: 502,
          name: "Bea Sintética",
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
    expect(
      screen.getByText(/Cliente actual: Ana Sintética\. El que elijas/),
    ).toBeTruthy();
    const field = await vi.waitFor(() => {
      const el = document.querySelector("#edit-q");
      if (!el) throw new Error("not yet");
      return el;
    });
    const picker = within(field.closest("fieldset")!);
    fireEvent.change(field, { target: { value: "bea" } });
    fireEvent.click(picker.getByRole("button", { name: "Buscar cliente" }));
    fireEvent.click(
      await picker.findByRole("button", { name: "Elegir Bea Sintética" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Guardar cambios" }));
    await vi.waitFor(() =>
      expect(edit).toHaveBeenCalledWith("o1", { version: 1, customer_ref: 502 }),
    );
  });

  it("shows the last page left when the current one is gone (T097)", async () => {
    mockPages({ "/special-orders": (q) => ({ orders: [SUMMARY], page_info: pageInfo(q, 50, { page: 1 }) }) }); // the service answers the last page it has
    renderAt(<OrdersScreen userRoles={["shop"]} />, "/pedidos?pagina=2");
    expect(await screen.findByText("SYN-1 · Pienso sintético × 2")).toBeTruthy();
    expect(screen.queryByText("No hay pedidos con estos filtros.")).toBeNull();
  });

  it("tells the buyer about approved units nobody ordered (T091)", async () => {
    mockOrders([SUMMARY]);
    vi.spyOn(api, "getOrderAttention").mockResolvedValue({
      lines: [
        {
          order_id: "o1",
          line_id: "l1",
          sku: "SYN-1",
          qty: 2,
          reason: "not_confirmed",
        },
      ],
    });
    renderAt(<OrdersScreen userRoles={["buyer"]} />);
    expect(
      await screen.findByText(/SYN-1 · 2 uds\. · Aprobado hace más de 7 días/),
    ).toBeTruthy();
  });
});

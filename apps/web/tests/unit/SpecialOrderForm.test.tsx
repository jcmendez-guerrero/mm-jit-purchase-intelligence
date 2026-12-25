// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, SpecialOrder } from "../../src/api/client";
import { SpecialOrderForm } from "../../src/features/orders/SpecialOrderForm";
import { lineError, toRequest } from "../../src/features/orders/ordersModel";
import { specialSplit } from "../../src/features/proposals/proposalModel";
import "../../src/i18n";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const ORDER: SpecialOrder = {
  id: "o1",
  version: 1,
  registered_by: "shop-1",
  registered_at: "2026-11-09T10:00:00Z",
  date_needed: null,
  customer_ref: null,
  customer_name: null,
  customer_state: "none",
  lines: [
    {
      id: "l1",
      sku: "SYN-1",
      description: null,
      qty: 2,
      state: "in_proposal",
      ordered_qty: 0,
      received_qty: 0,
      handed_over_qty: 0,
      flags: [],
      stock: { available: 4, as_of: "2026-11-09" },
    },
  ],
};

describe("ordersModel", () => {
  it("validates quantity and needs a SKU or a short name", () => {
    expect(
      lineError({ sku: "SYN-1", name: null, description: "", qty: "0" }),
    ).toBe("orders.error.qty");
    expect(
      lineError({ sku: "SYN-1", name: null, description: "", qty: "1,5" }),
    ).toBe("orders.error.qty");
    expect(
      lineError({ sku: null, name: null, description: "  ", qty: "1" }),
    ).toBe("orders.error.product");
    expect(
      lineError({
        sku: null,
        name: null,
        description: "x".repeat(121),
        qty: "1",
      }),
    ).toBe("orders.error.description_long");
    expect(
      toRequest(
        [{ sku: null, name: null, description: " Champú ", qty: "2" }],
        "",
      ),
    ).toEqual({ lines: [{ description: "Champú", qty: 2 }] });
    expect(
      toRequest(
        [{ sku: "SYN-1", name: "x", description: "", qty: "3" }],
        "2026-12-01",
      ),
    ).toEqual({ lines: [{ sku: "SYN-1", qty: 3 }], date_needed: "2026-12-01" });
  });

  it("splits the customer units from the calculated need", () => {
    const line = {
      special_order_qty: 2,
      explanation: { need: 5, special_orders: [{ order_id: "o1", qty: 2 }] },
    } as never;
    expect(specialSplit(line)).toEqual({
      special: 2,
      calculated: 3,
      orders: 1,
    });
    expect(specialSplit({ explanation: { need: 5 } } as never)).toBeNull();
  });
});

describe("SpecialOrderForm", () => {
  it("finds a product by SKU or name, registers it with one key and shows stock with its date", async () => {
    const searchSpy = vi
      .spyOn(api, "searchOrderProducts")
      .mockResolvedValue({
        products: [{ sku: "SYN-1", name: "Pienso sintético" }],
      });
    const create = vi.spyOn(api, "createSpecialOrder").mockResolvedValue(ORDER);
    render(<SpecialOrderForm />);
    fireEvent.change(screen.getByLabelText("Buscar producto"), {
      target: { value: "pien" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Buscar" }));
    expect(searchSpy).toHaveBeenCalledWith("pien");
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Elegir SYN-1 · Pienso sintético",
      }),
    );
    fireEvent.change(screen.getByLabelText("Cantidad"), {
      target: { value: "2" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Registrar pedido" }));
    expect(
      await screen.findByText(/disponibles 4 a 09\/11\/2026/),
    ).toBeTruthy();
    expect(create.mock.calls[0]![0]).toEqual({
      lines: [{ sku: "SYN-1", qty: 2 }],
    });
    expect(typeof create.mock.calls[0]![1]).toBe("string");
  });

  it("shows the stock before saving, and says when the order waits for the next proposal (T071, T085)", async () => {
    vi.spyOn(api, "searchOrderProducts").mockResolvedValue({
      products: [{ sku: "SYN-1", name: "Pienso sintético" }],
    });
    vi.spyOn(api, "getOrderProductStock").mockResolvedValue({
      sku: "SYN-1",
      stock: { available: 7, as_of: "2026-11-08" },
    });
    const create = vi.spyOn(api, "createSpecialOrder").mockResolvedValue({
      ...ORDER,
      lines: [{ ...ORDER.lines[0]!, state: "pending" }],
    });
    render(<SpecialOrderForm />);
    fireEvent.change(screen.getByLabelText("Buscar producto"), {
      target: { value: "pien" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Buscar" }));
    fireEvent.click(await screen.findByRole("button", { name: /Elegir SYN-1/ }));
    expect(
      await screen.findByText(/disponibles 7 a 08\/11\/2026/),
    ).toBeTruthy();
    expect(create).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Registrar pedido" }));
    expect(
      await screen.findByText(/Entrará en la siguiente propuesta/),
    ).toBeTruthy();
  });

  it("warns against customer or health data for a product not in the catalogue and refuses a bad quantity", async () => {
    const create = vi.spyOn(api, "createSpecialOrder");
    render(<SpecialOrderForm />);
    expect(
      screen.getByText(/No escribas datos del cliente ni de salud del animal/),
    ).toBeTruthy();
    fireEvent.change(
      screen.getByLabelText("Nombre del producto si no está en el catálogo"),
      { target: { value: "Champú 250 ml" } },
    );
    fireEvent.change(screen.getByLabelText("Cantidad"), {
      target: { value: "0" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Registrar pedido" }));
    expect(
      await screen.findByText("Escribe una cantidad entera de 1 o más."),
    ).toBeTruthy();
    expect(create).not.toHaveBeenCalled();
  });

  it("says that an earlier attempt was registered, and lets a different order be saved (T102)", async () => {
    const create = vi
      .spyOn(api, "createSpecialOrder")
      .mockRejectedValueOnce(new ApiError(422, "idempotency_key_reuse"))
      .mockResolvedValue(ORDER);
    const registered = vi.fn();
    render(<SpecialOrderForm onRegistered={registered} />);
    fireEvent.change(
      screen.getByLabelText("Nombre del producto si no está en el catálogo"),
      { target: { value: "Champú 250 ml" } },
    );
    fireEvent.click(screen.getByRole("button", { name: "Registrar pedido" }));
    expect(
      await screen.findByText(/ese pedido ya está registrado/),
    ).toBeTruthy();
    expect(registered).toHaveBeenCalledTimes(1); // the list shows it
    fireEvent.click(screen.getByRole("button", { name: "Registrar pedido" }));
    await vi.waitFor(() => expect(create).toHaveBeenCalledTimes(2));
    expect(create.mock.calls[1]![1]).not.toBe(create.mock.calls[0]![1]);
  });

  it("keeps what was typed when the server refuses", async () => {
    vi.spyOn(api, "createSpecialOrder").mockRejectedValue(new Error("network"));
    render(<SpecialOrderForm />);
    fireEvent.change(
      screen.getByLabelText("Nombre del producto si no está en el catálogo"),
      { target: { value: "Champú 250 ml" } },
    );
    fireEvent.click(screen.getByRole("button", { name: "Registrar pedido" }));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(
      (
        screen.getByLabelText(
          "Nombre del producto si no está en el catálogo",
        ) as HTMLInputElement
      ).value,
    ).toBe("Champú 250 ml");
  });
});

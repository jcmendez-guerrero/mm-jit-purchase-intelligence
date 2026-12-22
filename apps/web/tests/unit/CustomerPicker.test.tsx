// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "../../src/api/client";
import { CustomerErasure } from "../../src/features/admin/CustomerErasure";
import { ChosenCustomer, CustomerPicker } from "../../src/features/orders/CustomerPicker";
import "../../src/i18n";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const ANA = { customer_ref: 501, name: "Ana Sintética", phone_masked: "••••••001", email_masked: null };

function Harness() {
  const [c, setC] = useState<ChosenCustomer | null>(null);
  return <CustomerPicker value={c} onChange={setC} />;
}

const fillNew = () => {
  fireEvent.click(screen.getByRole("button", { name: "Crear cliente nuevo" }));
  fireEvent.change(screen.getByLabelText("Nombre del cliente"), { target: { value: "Ana S." } });
  fireEvent.change(screen.getByLabelText("Teléfono"), { target: { value: "600000001" } });
};

describe("CustomerPicker", () => {
  it("finds a customer and shows only masked contact data", async () => {
    vi.spyOn(api, "searchCustomers").mockResolvedValue({ matches: [ANA] });
    render(<Harness />);
    expect(screen.getByText("Sin cliente")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Buscar cliente en Siweb"), { target: { value: "ana" } });
    fireEvent.click(screen.getByRole("button", { name: "Buscar cliente" }));
    fireEvent.click(await screen.findByRole("button", { name: "Elegir Ana Sintética · ••••••001" }));
    expect(screen.getByText("Cliente: Ana Sintética")).toBeTruthy();
  });

  it("shows the probable duplicate and creates only when told it is another person", async () => {
    vi.spyOn(api, "searchCustomers").mockResolvedValue({ matches: [ANA] });
    const create = vi.spyOn(api, "createCustomer").mockRejectedValueOnce(new ApiError(409, "customer_probable_duplicate")).mockResolvedValue({ customer_ref: 777, name: "Ana S." });
    render(<Harness />);
    fillNew();
    fireEvent.click(screen.getByRole("button", { name: "Crear cliente en Siweb" }));
    const list = await screen.findByRole("list", { name: "Clientes parecidos" });
    expect(within(list).getByText(/Ana Sintética/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Es otra persona: crear igualmente" }));
    expect(await screen.findByText("Cliente: Ana S.")).toBeTruthy();
    expect(create).toHaveBeenLastCalledWith({ name: "Ana S.", phone: "600000001", confirm_no_duplicate: true });
  });

  it("keeps what was typed when the second factor is stale", async () => {
    vi.spyOn(api, "createCustomer").mockRejectedValue(new ApiError(403, "auth_mfa_stale"));
    render(<Harness />);
    fillNew();
    fireEvent.click(screen.getByRole("button", { name: "Crear cliente en Siweb" }));
    expect(await screen.findByText(/volver a verificar tu segundo factor/)).toBeTruthy();
    expect((screen.getByLabelText("Nombre del cliente") as HTMLInputElement).value).toBe("Ana S.");
  });

  it("hides the customer controls when customers are not available", async () => {
    vi.spyOn(api, "searchCustomers").mockRejectedValue(new ApiError(503, "customers_unavailable"));
    render(<Harness />);
    fireEvent.change(screen.getByLabelText("Buscar cliente en Siweb"), { target: { value: "ana" } });
    fireEvent.click(screen.getByRole("button", { name: "Buscar cliente" }));
    expect(await screen.findByText(/Puedes guardar el pedido sin cliente/)).toBeTruthy();
    expect(screen.queryByLabelText("Buscar cliente en Siweb")).toBeNull();
    expect(screen.queryByRole("button", { name: "Crear cliente nuevo" })).toBeNull();
  });
});

describe("CustomerErasure", () => {
  it("blocks after confirmation and reminds that the Siweb contact is handled in Siweb", async () => {
    const erase = vi.spyOn(api, "eraseCustomer").mockResolvedValue({ blocked_orders: 2 });
    render(<CustomerErasure />);
    fireEvent.change(screen.getByLabelText("Referencia del cliente en Siweb"), { target: { value: "501" } });
    fireEvent.click(screen.getByRole("button", { name: "Bloquear datos del cliente" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Bloquear datos del cliente" }));
    expect(await screen.findByText(/Datos bloqueados en 2 pedidos\. .*gestiona su supresión directamente en Siweb/)).toBeTruthy();
    expect(erase).toHaveBeenCalledWith(501);
  });
});

// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "../../src/api/client";
import { CustomerErasure } from "../../src/features/admin/CustomerErasure";
import { ChosenCustomer, CustomerPicker } from "../../src/features/orders/CustomerPicker";
import "../../src/i18n";

beforeEach(() => {
  vi.spyOn(api, "getCustomersStatus").mockResolvedValue({ enabled: true });
  vi.spyOn(api, "getAuthConfig").mockResolvedValue({ mode: "entra" });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const ANA = { customer_ref: 501, name: "Ana Sintética", phone_masked: "••••••001", email_masked: null };

function Harness() {
  const [c, setC] = useState<ChosenCustomer | null>(null);
  return <CustomerPicker value={c} onChange={setC} />;
}

const confirm = () => fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Crear cliente en Siweb" }));
const fillNew = async () => {
  fireEvent.click(await screen.findByRole("button", { name: "Crear cliente nuevo" }));
  fireEvent.change(screen.getByLabelText("Nombre del cliente"), { target: { value: "Ana S." } });
  fireEvent.change(screen.getByLabelText("Teléfono"), { target: { value: "600000001" } });
};

describe("CustomerPicker", () => {
  it("finds a customer and shows only masked contact data", async () => {
    vi.spyOn(api, "searchCustomers").mockResolvedValue({ matches: [ANA] });
    render(<Harness />);
    expect(screen.getByText("Sin cliente")).toBeTruthy();
    fireEvent.change(await screen.findByLabelText("Buscar cliente en Siweb"), { target: { value: "ana" } });
    fireEvent.click(screen.getByRole("button", { name: "Buscar cliente" }));
    fireEvent.click(await screen.findByRole("button", { name: "Elegir Ana Sintética · ••••••001" }));
    expect(screen.getByText("Cliente: Ana Sintética")).toBeTruthy();
  });

  it("shows the typed data for confirmation before anything is sent (T074)", async () => {
    const create = vi.spyOn(api, "createCustomer").mockResolvedValue({ customer_ref: 777, name: "Ana S." });
    render(<Harness />);
    await fillNew();
    fireEvent.click(screen.getByRole("button", { name: "Crear cliente en Siweb" }));
    expect(within(screen.getByRole("dialog")).getByText(/Ana S\. · 600000001/)).toBeTruthy();
    expect(create).not.toHaveBeenCalled();
    confirm();
    expect(await screen.findByText("Cliente: Ana S.")).toBeTruthy();
  });

  it("shows the probable duplicate and creates only when told it is another person", async () => {
    const search = vi.spyOn(api, "searchCustomers");
    const create = vi.spyOn(api, "createCustomer").mockRejectedValueOnce(new ApiError(409, "customer_probable_duplicate", undefined, undefined, [ANA])).mockResolvedValue({ customer_ref: 777, name: "Ana S." });
    render(<Harness />);
    await fillNew();
    fireEvent.click(screen.getByRole("button", { name: "Crear cliente en Siweb" }));
    confirm();
    const list = await screen.findByRole("list", { name: "Clientes parecidos" });
    expect(within(list).getByText(/Ana Sintética/)).toBeTruthy();
    expect(search).not.toHaveBeenCalled();             // the matches come with the answer, so an e-mail duplicate is not missed
    fireEvent.click(screen.getByRole("button", { name: "Es otra persona: crear igualmente" }));
    expect(await screen.findByText("Cliente: Ana S.")).toBeTruthy();
    expect(create).toHaveBeenLastCalledWith({ name: "Ana S.", phone: "600000001", confirm_no_duplicate: true });
  });

  it("keeps what was typed when the second factor is stale", async () => {
    vi.spyOn(api, "createCustomer").mockRejectedValue(new ApiError(403, "auth_mfa_stale"));
    render(<Harness />);
    await fillNew();
    fireEvent.click(screen.getByRole("button", { name: "Crear cliente en Siweb" }));
    confirm();
    expect(await screen.findByText(/volver a verificar tu segundo factor/)).toBeTruthy();
    expect((screen.getByLabelText("Nombre del cliente") as HTMLInputElement).value).toBe("Ana S.");
    // T100: a new verification in another tab, so the page and what was typed stay
    const link = await screen.findByRole("link", { name: "Verificar de nuevo (se abre en otra pestaña)" });
    expect(link.getAttribute("href")).toBe("/api/auth/login?renew=1");
    expect(link.getAttribute("target")).toBe("_blank");
  });

  it("verifies again in place with the local sign-in, and the customer can then be created (T100)", async () => {
    vi.spyOn(api, "getAuthConfig").mockResolvedValue({ mode: "dev" });
    vi.spyOn(api, "getMe").mockResolvedValue({ user_id: "shop-1", roles: ["shop"] } as never);
    const login = vi.spyOn(api, "devLogin").mockResolvedValue({} as never);
    vi.spyOn(api, "createCustomer").mockRejectedValueOnce(new ApiError(403, "auth_mfa_stale")).mockResolvedValue({ customer_ref: 777, name: "Ana S." });
    render(<Harness />);
    await fillNew();
    fireEvent.click(screen.getByRole("button", { name: "Crear cliente en Siweb" }));
    confirm();
    fireEvent.click(await screen.findByRole("button", { name: "Verificar de nuevo" }));
    expect(await screen.findByText(/Verificado\. Repite la acción/)).toBeTruthy();
    expect(login).toHaveBeenCalledWith("shop-1", ["shop"]);
    fireEvent.click(screen.getByRole("button", { name: "Crear cliente en Siweb" }));
    confirm();
    expect(await screen.findByText("Cliente: Ana S.")).toBeTruthy();
  });

  it("hides the customer controls while customers are switched off (T084)", async () => {
    vi.spyOn(api, "getCustomersStatus").mockResolvedValue({ enabled: false });
    render(<Harness />);
    expect(await screen.findByText(/Puedes guardar el pedido sin cliente/)).toBeTruthy();
    expect(screen.queryByLabelText("Buscar cliente en Siweb")).toBeNull();
    expect(screen.queryByRole("button", { name: "Crear cliente nuevo" })).toBeNull();
  });

  it("allows a new attempt after a temporary failure (T084)", async () => {
    vi.spyOn(api, "searchCustomers").mockRejectedValueOnce(new ApiError(503, "customers_unavailable")).mockResolvedValue({ matches: [ANA] });
    render(<Harness />);
    fireEvent.change(await screen.findByLabelText("Buscar cliente en Siweb"), { target: { value: "ana" } });
    fireEvent.click(screen.getByRole("button", { name: "Buscar cliente" }));
    expect(await screen.findByText(/Puedes guardar el pedido sin cliente/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Buscar cliente" }));
    expect(await screen.findByRole("button", { name: /Elegir Ana Sintética/ })).toBeTruthy();
  });
});

describe("CustomerErasure", () => {
  const erase = async () => {
    fireEvent.click(screen.getByRole("button", { name: "Bloquear datos del cliente" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Ana Sintética/)).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: "Bloquear datos del cliente" }));
  };

  it("blocks a customer found by search and reminds that the Siweb contact is handled in Siweb (T080)", async () => {
    vi.spyOn(api, "searchCustomers").mockResolvedValue({ matches: [ANA] });
    const call = vi.spyOn(api, "eraseCustomer").mockResolvedValue({ blocked_orders: 2 });
    render(<CustomerErasure />);
    fireEvent.change(await screen.findByLabelText("Buscar cliente en Siweb"), { target: { value: "ana" } });
    fireEvent.click(screen.getByRole("button", { name: "Buscar cliente" }));
    fireEvent.click(await screen.findByRole("button", { name: /Elegir Ana Sintética/ }));
    expect(screen.queryByRole("button", { name: "Crear cliente nuevo" })).toBeNull();
    await erase();
    expect(await screen.findByText(/Datos bloqueados en 2 pedidos\. .*gestiona su supresión directamente en Siweb/)).toBeTruthy();
    expect(call).toHaveBeenCalledWith(501);
  });

  it("offers to verify again when the second factor is stale (T100)", async () => {
    vi.spyOn(api, "eraseCustomer").mockRejectedValue(new ApiError(403, "auth_mfa_stale"));
    render(<CustomerErasure fromOrder={{ customer_ref: 501, name: "Ana Sintética" }} />);
    fireEvent.click(screen.getByRole("button", { name: "Elegir el cliente del pedido abierto: Ana Sintética" }));
    await erase();
    expect(await screen.findByRole("link", { name: /Verificar de nuevo/ })).toBeTruthy();
    expect(screen.getByText("Cliente: Ana Sintética")).toBeTruthy();
  });

  it("offers the customer of the open order, also when Siweb is switched off (T080)", async () => {
    vi.spyOn(api, "getCustomersStatus").mockResolvedValue({ enabled: false });
    const call = vi.spyOn(api, "eraseCustomer").mockResolvedValue({ blocked_orders: 1 });
    render(<CustomerErasure fromOrder={{ customer_ref: 501, name: "Ana Sintética" }} />);
    fireEvent.click(screen.getByRole("button", { name: "Elegir el cliente del pedido abierto: Ana Sintética" }));
    await erase();
    await vi.waitFor(() => expect(call).toHaveBeenCalledWith(501));
  });
});

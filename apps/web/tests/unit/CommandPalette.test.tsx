// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, type ProductSearch } from "../../src/api/client";
import { CommandPalette } from "../../src/app/CommandPalette";
import { itemsFor } from "../../src/app/routes";
import "../../src/i18n";

/** T018 — quick-jump: opens by shortcut and button, combobox/listbox, accent-insensitive, role-filtered; and products (feature 023, T082). */

const none: ProductSearch = { total: 0, products: [] };
beforeEach(() => {
  vi.spyOn(api, "searchProducts").mockResolvedValue(none);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const Where: React.FC = () => <output data-testid="where">{useLocation().pathname}</output>;

function setup(roles: string[] = ["viewer", "buyer"]) {
  return render(
    <MemoryRouter initialEntries={["/panel"]}>
      <CommandPalette items={itemsFor(roles)} />
      <Where />
    </MemoryRouter>,
  );
}

const open = () => fireEvent.click(screen.getByRole("button", { name: "Buscar pantalla o producto" }));

describe("CommandPalette", () => {
  it("opens from the visible button", () => {
    setup();
    open();
    expect(screen.getByRole("combobox")).toBeTruthy();
    expect(screen.getByRole("listbox")).toBeTruthy();
  });

  it("opens with Ctrl+K and Cmd+K", () => {
    setup();
    fireEvent.keyDown(document, { key: "k", ctrlKey: true });
    expect(screen.getByRole("combobox")).toBeTruthy();
    cleanup();
    setup();
    fireEvent.keyDown(document, { key: "k", metaKey: true });
    expect(screen.getByRole("combobox")).toBeTruthy();
  });

  it("filters screens ignoring case and accents", () => {
    setup();
    open();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "CONFIGURACION" } });
    const options = screen.getAllByRole("option").map((o) => o.textContent);
    expect(options.some((t) => t?.includes("Configuración"))).toBe(true);
    expect(options.some((t) => t?.includes("Escenarios"))).toBe(false);
  });

  it("ranks an exact name before a name that merely contains the text", () => {
    setup();
    open();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "proveedores" } });
    const options = screen.getAllByRole("option").map((o) => o.textContent ?? "");
    expect(options[0]).toContain("Proveedores");
    expect(options[0]).not.toContain("Costes");
    expect(options.some((t) => t.includes("Costes y proveedores"))).toBe(true);
  });

  it("offers only screens the role may use", () => {
    setup(["viewer"]);
    open();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "admin" } });
    expect(screen.queryAllByRole("option")).toHaveLength(0);
    expect(screen.getByText("No hay pantallas que coincidan.")).toBeTruthy();
  });

  it("navigates to the chosen screen with Enter and closes", () => {
    setup();
    open();
    const input = screen.getByRole("combobox");
    fireEvent.change(input, { target: { value: "costes" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(screen.getByTestId("where").textContent).toBe("/costes");
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it("moves the active option with the arrow keys and navigates on click", () => {
    setup();
    open();
    const input = screen.getByRole("combobox");
    fireEvent.keyDown(input, { key: "ArrowDown" });
    const active = input.getAttribute("aria-activedescendant");
    expect(active).toBeTruthy();
    expect(document.getElementById(active ?? "")?.getAttribute("aria-selected")).toBe("true");
    fireEvent.click(screen.getByRole("option", { name: /Propuestas de compra/ }));
    expect(screen.getByTestId("where").textContent).toBe("/propuestas");
  });

  it("closes with Escape and returns focus to the button", () => {
    setup();
    const button = screen.getByRole("button", { name: "Buscar pantalla o producto" });
    button.focus();
    open();
    fireEvent.keyDown(screen.getByRole("combobox"), { key: "Escape" });
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(document.activeElement).toBe(button);
  });
});

describe("CommandPalette products", () => {
  const type = (value: string) => fireEvent.change(screen.getByRole("combobox"), { target: { value } });
  const product = (sku: string, origin: "erp" | "local_export" = "erp") => ({ sku, name: `Champú sintético ${sku}`, origin });

  it("shows products apart from screens, by SKU and name, and opens the page of the chosen one with the keyboard", async () => {
    const spy = vi.spyOn(api, "searchProducts").mockResolvedValue({ total: 30, products: [product("COS/1"), product("COS-2", "local_export")] });
    setup();
    open();
    type("cos");
    const group = await screen.findByRole("group", { name: "Productos" });
    expect(spy).toHaveBeenCalledTimes(1);
    expect(within(group).getAllByRole("option").map((o) => o.textContent)).toEqual(["COS/1 · Champú sintético COS/1Producto", "COS-2 · Champú sintético COS-2Producto de la carga local"]);
    expect(within(screen.getByRole("group", { name: "Pantallas" })).getAllByRole("option").length).toBeGreaterThan(0);
    expect(screen.getByText("Se muestran 2 de 30 productos. Escribe más para acotar.")).toBeTruthy();
    const input = screen.getByRole("combobox");
    fireEvent.keyDown(input, { key: "ArrowUp" });
    fireEvent.keyDown(input, { key: "ArrowUp" });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(screen.getByTestId("where").textContent).toBe("/panel/skus/COS%2F1");
  });

  it("asks from three characters on, and only the last text counts", async () => {
    const answers: Record<string, (r: ProductSearch) => void> = {};
    const spy = vi.spyOn(api, "searchProducts").mockImplementation((q) => new Promise((done) => (answers[q] = done)));
    setup();
    open();
    type("sy");
    await new Promise((r) => setTimeout(r, 350));
    expect(spy).not.toHaveBeenCalled();
    type("syn");
    await waitFor(() => expect(answers.syn).toBeTruthy());
    type("syn-2");
    await waitFor(() => expect(answers["syn-2"]).toBeTruthy());
    answers["syn-2"]!({ total: 1, products: [product("SYN-2")] });
    await screen.findByText(/SYN-2 ·/);
    answers.syn!({ total: 1, products: [product("SYN-1")] });
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.queryByText(/SYN-1 ·/)).toBeNull();
  });

  it("tells no match from a failure, and still shows the screens", async () => {
    const spy = vi.spyOn(api, "searchProducts").mockResolvedValue(none);
    setup();
    open();
    type("panel");
    expect(await screen.findByText("Ningún producto coincide con el texto.")).toBeTruthy();
    spy.mockRejectedValue(new Error("x"));
    type("pane");
    expect(await screen.findByText("No se han podido buscar los productos. Vuelve a intentarlo.")).toBeTruthy();
    expect(screen.getAllByRole("option").some((o) => o.textContent?.includes("Panel"))).toBe(true);
  });

  it("offers no products to a shop-only user", async () => {
    setup(["shop"]);
    fireEvent.click(screen.getByRole("button", { name: "Ir a una pantalla" }));
    type("pedidos");
    await new Promise((r) => setTimeout(r, 350));
    expect(api.searchProducts).not.toHaveBeenCalled();
    expect(screen.getAllByRole("option")).toHaveLength(1);
  });
});

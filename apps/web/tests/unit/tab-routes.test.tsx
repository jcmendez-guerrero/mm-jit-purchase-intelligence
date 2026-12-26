// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";
import { RouteTabs } from "../../src/app/RouteTabs";
import "../../src/i18n";

/** T033 (023): tabs with their own address, permitted per role. */

const Where = () => <output>{useLocation().pathname}</output>;
const show = (path: string, roles: string[], id = "configuracion") =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Where />
      <Routes>
        <Route path={`/${id}/:tab?`} element={<RouteTabs screen={id} userRoles={roles}>{(tab) => <p>contenido de {tab}</p>}</RouteTabs>} />
      </Routes>
    </MemoryRouter>,
  );

afterEach(cleanup);

describe("tabs with an address", () => {
  it.each([["/configuracion", "configuracion", "compras"], ["/administracion", "administracion", "estado"]])("the old address %s opens the first permitted tab", (path, id, first) => {
    show(path, ["admin"], id);
    expect(screen.getByRole("status").textContent).toBe(`/${id}/${first}`);
    expect(screen.getByText(`contenido de ${first}`)).toBeTruthy();
  });

  it("opens the tab named in the address", () => {
    show("/configuracion/demanda", ["viewer"]);
    expect(screen.getByRole("tab", { selected: true }).textContent).toBe("Demanda y criticidad");
  });

  it("says so for an unknown tab and offers the first one", () => {
    show("/configuracion/no-existe", ["viewer"]);
    expect(screen.getByText("Esta pestaña no existe.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Ir a Compras" }).getAttribute("href")).toBe("/configuracion/compras");
    expect(screen.queryByRole("tab")).toBeNull();
  });

  it("refuses a tab the role may not use, without showing its content", () => {
    show("/configuracion/auditoria", ["viewer", "buyer"]);
    expect(screen.getByText("Tu rol no permite ver esta pestaña.")).toBeTruthy();
    expect(screen.queryByText(/contenido de/)).toBeNull();
    cleanup();
    show("/configuracion", ["viewer", "buyer"]);
    expect(screen.queryByRole("tab", { name: "Auditoría de reglas" })).toBeNull();
    cleanup();
    show("/configuracion/auditoria", ["admin"]);
    expect(screen.getByText("contenido de auditoria")).toBeTruthy();
  });
});

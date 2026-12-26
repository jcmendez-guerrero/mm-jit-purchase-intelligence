// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";
import type { UserSession } from "../../src/api/client";
import { AppShell } from "../../src/app/AppShell";
import { NotFound } from "../../src/app/NotFound";
import { PageActions } from "../../src/ui/PageActions";
import "../../src/i18n";

// Feature 021 (US5): the header names the person, never shows the internal id, and shows the roles as assigned in Spanish.

const ID = "00000000-0000-4000-8000-000000000021";
const base: UserSession = { user_id: ID, roles: ["admin", "approver", "buyer", "viewer"], granted_roles: ["admin"], mfa_auth_time: "", csrf_token: "c" };

function shell(session: UserSession) {
  return render(
    <MemoryRouter>
      <AppShell session={session} roles={session.roles} sessionExpired={false} onLogout={() => undefined} />
    </MemoryRouter>,
  );
}

afterEach(cleanup);

describe("header user block", () => {
  it.each([
    [{ name: "Ana Prueba", email: "ana@example.invalid" }, "Ana Prueba"],
    [{ name: "", email: "ana@example.invalid" }, "ana@example.invalid"],
    [{}, "Usuario"],
  ])("shows the name, else the e-mail, else a generic label (%j)", (extra, shown) => {
    const { container } = shell({ ...base, ...extra });
    expect(screen.getByText(shown)).toBeTruthy();
    expect(container.textContent).not.toContain(ID);
  });

  it("lists the granted roles with their Spanish labels, not the included ones", () => {
    shell({ ...base, name: "Ana Prueba" });
    expect(screen.getByText("Administrador")).toBeTruthy();
    expect(screen.queryByText(/Comprador/)).toBeNull();
  });
});

describe("page heading", () => {
  const at = (path: string) => render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route element={<AppShell session={base} roles={base.roles} sessionExpired={false} onLogout={() => undefined} />}>
          <Route path="propuestas" element={<PageActions><button>Acción</button></PageActions>} />
          <Route path="configuracion/:tab?" element={<p>pestaña</p>} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </MemoryRouter>,
  );

  it("stays, with its actions, when the address ends in a slash (T115)", async () => {
    at("/propuestas/");
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Propuestas de compra");
    expect(await screen.findByRole("button", { name: "Acción" })).toBeTruthy();
  });

  it.each(["/no-existe", "/configuracion/compras/x", "/propuestas/x"])("is one, with a trail, on the unknown address %s (T121)", (path) => {
    const { container } = at(path);
    expect(screen.getAllByRole("heading", { level: 1 }).map((h) => h.textContent)).toEqual(["Esta página no existe."]);
    expect(container.querySelector(".mmi-page-header__trail a")?.getAttribute("href")).toBe("/panel");
  });
});

describe("collapsed navigation", () => {
  it("closes the names beside the icons with Escape, the collapse button's too, until pointing again (T104)", () => {
    const { container } = shell(base);
    const rail = container.querySelector(".mmi-rail")!;
    fireEvent.keyDown(document, { key: "Escape" });
    expect(rail.className).toContain("mmi-rail--labels-off");
    fireEvent.mouseOver(rail.querySelector("button")!);
    expect(rail.className).not.toContain("mmi-rail--labels-off");
  });
});

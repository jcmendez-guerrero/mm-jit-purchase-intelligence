// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";
import type { UserSession } from "../../src/api/client";
import { AppShell } from "../../src/app/AppShell";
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

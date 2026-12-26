// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, type UserSession } from "../../src/api/client";
import type { DataStatus } from "../../src/api/generated/dto/data_status.v1.schema";
import { AppShell } from "../../src/app/AppShell";
import { NAV_ITEMS } from "../../src/app/routes";
import "../../src/i18n";

// Feature 023 (T026): the banner that explains missing, partial or old ERP data.

const AS_OF = "2026-12-20T09:00:00+00:00";
const TEXT = /Siweb/;

function show(answer: DataStatus | Error, { path = "/panel", role = "viewer" } = {}) {
  const call = vi.spyOn(api, "getDataStatus");
  if (answer instanceof Error) call.mockRejectedValue(answer);
  else call.mockResolvedValue(answer);
  const session: UserSession = { user_id: "u", roles: [role], mfa_auth_time: "", csrf_token: "c" };
  render(
    <MemoryRouter initialEntries={[path]}>
      <AppShell session={session} roles={[role]} sessionExpired={false} onLogout={() => undefined} />
    </MemoryRouter>,
  );
  return call;
}

const status = (state: DataStatus["state"], as_of: string | null = null): DataStatus => ({ state, as_of });

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("data status banner", () => {
  it.each([
    [status("never"), "Todavía no se han recibido datos de Siweb: ninguna recogida ha informado de su resultado."],
    [status("loading"), "Los datos de Siweb aún están llegando: las cifras son parciales."],
    [status("failing"), "La recogida de datos de Siweb ha fallado o está bloqueada. Todavía no hay datos."],
  ])("explains %j", async (answer, text) => {
    show(answer);
    expect((await screen.findByRole("status")).textContent?.trim()).toBe(text);
    expect(screen.queryByRole("link", { name: "Ver estado de la recogida" })).toBeNull();
  });

  it("dates the data when the collection fails after a success", async () => {
    show(status("failing", AS_OF));
    expect((await screen.findByRole("status")).textContent).toMatch(/bloqueada\. Datos del 20\/12\/26/);
  });

  it("offers the collection status to an administrator only", async () => {
    show(status("never"), { role: "admin" });
    expect((await screen.findByRole("link", { name: "Ver estado de la recogida" })).getAttribute("href")).toBe("/administracion");
  });

  it.each([status("complete", AS_OF), new Error("downstream_unavailable")])("stays silent for %s", async (answer) => {
    const call = show(answer);
    await waitFor(() => expect(call).toHaveBeenCalled());
    expect(screen.queryByText(TEXT, { selector: ".mmi-banner p" })).toBeNull();
  });

  it("appears only on the screens that show ERP data", () => {
    expect(NAV_ITEMS.filter((i) => i.erpData).map((i) => i.id).sort()).toEqual(["calidad", "costes", "escenarios", "panel", "propuestas", "proveedores"]);
    expect(show(status("never"), { path: "/importaciones" })).not.toHaveBeenCalled();
  });
});

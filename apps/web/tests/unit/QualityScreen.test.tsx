// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../../src/api/client";
import { QualityScreen } from "../../src/features/quality/QualityScreen";
import { formatDateTime } from "../../src/i18n/formatters";
import "../../src/i18n";
import { confirmAction } from "./confirm";

const item = { id: 7, sku: "SYN-042", reason: "Ajuste", quantity: -1, codes: ["negative_quantity"], created_at: "2026-11-01T10:30:00Z" };

const issue = { sku: "SYN-077", kind: "lots", entity: "variant", code: "unusable_stock_detail", first_seen_at: "2026-12-20T02:30:00Z", last_seen_at: "2026-12-20T02:30:00Z" };

beforeEach(() => {
  vi.spyOn(api, "getImportErrors").mockResolvedValue({ count: 1, items: [item] });
  vi.spyOn(api, "getSyncIssues").mockResolvedValue({ total: 0, items: [] });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("QualityScreen review list (MMI-13, data_quality_review.v1)", () => {
  it("shows the SKU, the movement reason and one badge per quality code", async () => {
    const { container } = render(<QualityScreen userRoles={["viewer"]} />);
    expect(await screen.findByText("SYN-042")).toBeTruthy();
    expect(screen.getByText("Ajuste")).toBeTruthy();
    expect(container.querySelectorAll(".mmi-badges > *")).toHaveLength(1);
  });

  it("shows 'Sin SKU' when the product has no SKU", async () => {
    vi.spyOn(api, "getImportErrors").mockResolvedValue({ count: 1, items: [{ ...item, sku: null }] });
    render(<QualityScreen userRoles={["viewer"]} />);
    expect(await screen.findByText("Sin SKU")).toBeTruthy();
  });
});

describe("QualityScreen decisions", () => {
  it("shows the creation time with the shared es-ES formatter", async () => {
    render(<QualityScreen userRoles={["viewer", "buyer"]} />);
    expect(await screen.findByText(formatDateTime(item.created_at))).toBeTruthy();
  });

  it("asks before ignoring a quarantined movement, names it, and sends nothing on cancel", async () => {
    const spy = vi.spyOn(api, "resolveImportError").mockResolvedValue();
    render(<QualityScreen userRoles={["viewer", "buyer"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "Descartar / Ignorar" }));
    const dialog = screen.getByRole("dialog", { name: "Ignorar el movimiento retenido" });
    expect(dialog.textContent).toContain("SYN-042");
    expect(dialog.textContent).toContain("no se deshace desde esta pantalla");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancelar" }));
    expect(spy).not.toHaveBeenCalled();
    expect(screen.getByText("#7")).toBeTruthy();
  });

  it("sends the same decision on confirm and removes the row", async () => {
    const spy = vi.spyOn(api, "resolveImportError").mockResolvedValue();
    render(<QualityScreen userRoles={["viewer", "buyer"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "Descartar / Ignorar" }));
    confirmAction();
    await waitFor(() => expect(spy).toHaveBeenCalledWith(7, "ignore"));
    await waitFor(() => expect(screen.queryByText("#7")).toBeNull());
  });

  it("asks before releasing too", async () => {
    const spy = vi.spyOn(api, "resolveImportError").mockResolvedValue();
    render(<QualityScreen userRoles={["viewer", "admin"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "Liberar movimiento" }));
    expect(screen.getByRole("dialog", { name: "Confirmar el movimiento retenido" })).toBeTruthy();
    confirmAction();
    await waitFor(() => expect(spy).toHaveBeenCalledWith(7, "release"));
  });

  it("offers no decision buttons to a viewer", async () => {
    render(<QualityScreen userRoles={["viewer"]} />);
    await screen.findByText("#7");
    expect(screen.queryByRole("button", { name: "Descartar / Ignorar" })).toBeNull();
  });
});

describe("QualityScreen catalogue and stock issues (feature 022, sync_issues_page.v1)", () => {
  it("lists each issue by SKU with its data kind and problem in Spanish, and pages on demand", async () => {
    const spy = vi.spyOn(api, "getSyncIssues").mockResolvedValue({ total: 51, items: [issue, { ...issue, sku: null, kind: "products", entity: "product", code: "malformed_record" }] });
    render(<QualityScreen userRoles={["viewer"]} />);
    const table = await screen.findByRole("table", { name: "Incidencias de catálogo y stock" });
    expect(within(table).getByText("SYN-077")).toBeTruthy();
    expect(within(table).getByText("Lotes y stock")).toBeTruthy();
    expect(within(table).getByText("Detalle de stock inutilizable")).toBeTruthy();
    expect(within(table).getByText("Sin producto")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Ver más" }));
    await waitFor(() => expect(spy).toHaveBeenLastCalledWith(50, 50));
  });

  it("reaches every issue without asking for more than one page at a time", async () => {
    const all = Array.from({ length: 260 }, (_, n) => ({ ...issue, sku: `SYN-${1000 + n}`, kind: "movements" as const, entity: "movement" as const, code: "malformed_record" as const }));
    const spy = vi.spyOn(api, "getSyncIssues").mockImplementation(async (limit = 50, offset = 0) => ({ total: all.length, items: all.slice(offset, offset + limit) }));
    render(<QualityScreen userRoles={["viewer"]} />);
    const pages = () => new Set(spy.mock.calls.map(([, offset]) => offset)).size;
    for (let n = 1; n < 6; n++) {
      await waitFor(() => expect(pages()).toBe(n));
      fireEvent.click(await screen.findByRole("button", { name: "Ver más" }));
    }
    await waitFor(() => expect(screen.queryByRole("button", { name: "Ver más" })).toBeNull());
    expect(spy.mock.calls.every(([limit]) => limit === 50)).toBe(true);
    expect(spy).toHaveBeenLastCalledWith(50, 250);
  });

  it("says so when there is no issue", async () => {
    render(<QualityScreen userRoles={["viewer"]} />);
    expect(await screen.findByText("✓ No hay incidencias de catálogo ni de stock.")).toBeTruthy();
  });

  it("shows a loading error for the list without hiding the rest of the screen", async () => {
    vi.spyOn(api, "getSyncIssues").mockRejectedValue(new Error("boom"));
    render(<QualityScreen userRoles={["viewer"]} />);
    expect(await screen.findByText("SYN-042")).toBeTruthy();
    await waitFor(() => expect(screen.getByRole("heading", { name: "Incidencias de catálogo y stock" }).parentElement?.querySelector("[role=alert], .mmi-error, .mmi-screen-state")).toBeTruthy());
  });
});

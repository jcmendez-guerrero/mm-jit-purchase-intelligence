// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../../src/api/client";
import { QualityScreen } from "../../src/features/quality/QualityScreen";
import { formatDateTime } from "../../src/i18n/formatters";
import "../../src/i18n";
import { confirmAction } from "./confirm";
import { mockPages, pageInfo, renderAt } from "./paged";

const item = { id: 7, sku: "SYN-042", reason: "adjustment_negative", quantity: -1, codes: ["negative_quantity"], created_at: "2026-11-01T10:30:00Z" };

const issue = { sku: "SYN-077", kind: "lots", entity: "variant", code: "unusable_stock_detail", first_seen_at: "2026-12-20T02:30:00Z", last_seen_at: "2026-12-20T02:30:00Z" };

const ERRORS = "/data-quality/import-errors";
const ISSUES = "/data-quality/sync-issues";

beforeEach(() => {
  mockPages({ [ERRORS]: (q) => ({ count: 1, items: [item], page_info: pageInfo(q, 1) }) });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("QualityScreen review list (MMI-13, data_quality_review.v1)", () => {
  it("shows the SKU, the movement reason and one badge per quality code", async () => {
    const { container } = renderAt(<QualityScreen userRoles={["viewer"]} />);
    expect(await screen.findByText("SYN-042")).toBeTruthy();
    expect(within(screen.getByRole("table", { name: "Calidad de datos y revisión de movimientos" })).getByText("Ajuste negativo")).toBeTruthy();
    expect(container.querySelectorAll(".mmi-badges > *")).toHaveLength(1);
  });

  it("pages the list and filters it by reason in the service, with the counts of the answer in the figures", async () => {
    const get = mockPages({ [ERRORS]: (q) => ({ count: 60, items: [{ ...item, sku: `SYN-042-${q.page}` }], page_info: pageInfo(q, 60, { total_all: 75 }) }), [ISSUES]: (q) => ({ total: 4, items: [], page_info: pageInfo(q, 4) }) });
    renderAt(<QualityScreen userRoles={["viewer"]} />, "/calidad?errores.motivo=adjustment_negative&errores.pagina=2");
    expect(await screen.findByText("SYN-042-2")).toBeTruthy();
    expect(get).toHaveBeenCalledWith(ERRORS, { page: 2, page_size: 50, reason: "adjustment_negative" });
    expect(get).toHaveBeenCalledWith(ISSUES, { page: 1, page_size: 50 });
    expect(screen.getByText("75")).toBeTruthy();                                   // the figure counts every record, not the filtered ones
  });

  it("shows 'Sin SKU' when the product has no SKU", async () => {
    mockPages({ [ERRORS]: (q) => ({ count: 1, items: [{ ...item, sku: null }], page_info: pageInfo(q, 1) }) });
    renderAt(<QualityScreen userRoles={["viewer"]} />);
    expect(await screen.findByText("Sin SKU")).toBeTruthy();
  });
});

describe("QualityScreen decisions", () => {
  it("shows the creation time with the shared es-ES formatter", async () => {
    renderAt(<QualityScreen userRoles={["viewer", "buyer"]} />);
    expect(await screen.findByText(formatDateTime(item.created_at))).toBeTruthy();
  });

  it("asks before ignoring a quarantined movement, names it, and sends nothing on cancel", async () => {
    const spy = vi.spyOn(api, "resolveImportError").mockResolvedValue();
    renderAt(<QualityScreen userRoles={["viewer", "buyer"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "Descartar / Ignorar" }));
    const dialog = screen.getByRole("dialog", { name: "Ignorar el movimiento retenido" });
    expect(dialog.textContent).toContain("SYN-042");
    expect(dialog.textContent).toContain(`movimiento del ${formatDateTime(item.created_at)}`);
    expect(dialog.textContent).toContain("no se deshace desde esta pantalla");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancelar" }));
    expect(spy).not.toHaveBeenCalled();
    expect(screen.getByText("SYN-042")).toBeTruthy();
  });

  it("sends the same decision on confirm and removes the row", async () => {
    let open = [item];
    mockPages({ [ERRORS]: (q) => ({ count: open.length, items: open, page_info: pageInfo(q, open.length) }) });
    const spy = vi.spyOn(api, "resolveImportError").mockImplementation(async () => { open = []; });
    renderAt(<QualityScreen userRoles={["viewer", "buyer"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "Descartar / Ignorar" }));
    confirmAction();
    await waitFor(() => expect(spy).toHaveBeenCalledWith(7, "ignore"));
    await waitFor(() => expect(screen.queryByText("SYN-042")).toBeNull());
  });

  it("asks before releasing too", async () => {
    const spy = vi.spyOn(api, "resolveImportError").mockResolvedValue();
    renderAt(<QualityScreen userRoles={["viewer", "admin"]} />);
    fireEvent.click(await screen.findByRole("button", { name: "Liberar movimiento" }));
    expect(screen.getByRole("dialog", { name: "Confirmar el movimiento retenido" })).toBeTruthy();
    confirmAction();
    await waitFor(() => expect(spy).toHaveBeenCalledWith(7, "release"));
  });

  it("offers no decision buttons to a viewer", async () => {
    renderAt(<QualityScreen userRoles={["viewer"]} />);
    await screen.findByText("SYN-042");
    expect(screen.queryByRole("button", { name: "Descartar / Ignorar" })).toBeNull();
  });
});

describe("QualityScreen catalogue and stock issues (feature 022, sync_issues_page.v1)", () => {
  it("lists each issue by SKU with its data kind and problem in Spanish, a page at a time", async () => {
    const get = mockPages({
      [ERRORS]: (q) => ({ count: 1, items: [item], page_info: pageInfo(q, 1) }),
      [ISSUES]: (q) => ({ total: 51, items: [issue, { ...issue, sku: null, kind: "products", entity: "product", code: "malformed_record" }], page_info: pageInfo(q, 51) }),
    });
    renderAt(<QualityScreen userRoles={["viewer"]} />);
    const table = await screen.findByRole("table", { name: "Incidencias de catálogo y stock" });
    expect(within(table).getByText("SYN-077")).toBeTruthy();
    expect(within(table).getByText("Lotes y stock")).toBeTruthy();
    expect(within(table).getByText("Detalle de stock inutilizable")).toBeTruthy();
    expect(within(table).getByText("Sin producto")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Siguiente" }));
    await waitFor(() => expect(get).toHaveBeenLastCalledWith(ISSUES, { page: 2, page_size: 50, version: "v1" }));
  });

  it("says so when there is no issue", async () => {
    renderAt(<QualityScreen userRoles={["viewer"]} />);
    expect(await screen.findByText("No hay incidencias de catálogo ni de stock.")).toBeTruthy();
  });

  it("shows a loading error for the list without hiding the rest of the screen", async () => {
    mockPages({ [ERRORS]: (q) => ({ count: 1, items: [item], page_info: pageInfo(q, 1) }), [ISSUES]: () => Promise.reject(new Error("boom")) });
    renderAt(<QualityScreen userRoles={["viewer"]} />);
    expect(await screen.findByText("SYN-042")).toBeTruthy();
    await waitFor(() => expect(screen.getByRole("heading", { name: "Incidencias de catálogo y stock" }).parentElement?.querySelector("[role=alert], .mmi-error, .mmi-screen-state")).toBeTruthy());
  });
});

// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, VariantDetail } from "../../src/api/client";
import { ProductDetail } from "../../src/features/dashboard/ProductDetail";
import es from "../../src/i18n/es-ES.json";
import "../../src/i18n";

/** Feature 022, T118 (SC-005): a product without a forecast always says why, in Spanish. Synthetic data only. */
const REASONS = ["discontinued", "new", "history_unreconciled", "pending_review", "too_sparse", "mostly_censored"]; // classification/segments.py
const day = { day: "2026-11-01", on_hand: 5, censored: false };

const show = (over: Partial<VariantDetail>) => {
  vi.spyOn(api, "getVariant").mockResolvedValue({
    variant: { sku: "SYN-1", name: "Producto sintético", pack_size: 1, uom: "unit", product: { status: "active" } },
    stock: { on_hand: 5, available: 5, reserved: 0, as_of: "2026-11-04" }, demand: [], flows: [], history: [], ...over,
  });
  vi.spyOn(api, "getSegmentHistoryBySku").mockResolvedValue({ sku: "SYN-1", history: [] });
  vi.spyOn(api, "getForecastBasis").mockRejectedValue(new Error("none"));
  render(<MemoryRouter><ProductDetail sku="SYN-1" onClose={() => undefined} /></MemoryRouter>);
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("labels a product of a local file (T122)", async () => {
  show({ variant: { sku: "SYN-1", name: "Producto sintético", pack_size: 1, uom: "unit", origin: "local_export", product: { status: "active" } } });
  expect(await screen.findByText("Producto de la carga local")).toBeTruthy();
});

describe("why a product has no forecast", () => {
  it("shows every reason and the pattern in Spanish, never as a code", async () => {
    show({ segment: { abc: "C", xyz: "Z", pattern: "lumpy", forecast_eligible: false, reasons: REASONS, metrics: {} }, history: [day] });
    const text = (await screen.findByText(/^Sin previsión estadística/)).textContent ?? "";
    for (const r of REASONS) {
      expect(es).toHaveProperty([`quality.explain.reason.${r}`]);
      expect(text).not.toContain(r);
    }
    expect(screen.getByText(/patrón demanda irregular/i)).toBeTruthy();
  });

  it.each([
    ["stock but no movement", {}, /no tiene movimientos/],
    ["unlimited stock", { variant: { sku: "SYN-1", name: "x", pack_size: 1, uom: "unit", is_infinite_stock: true, product: {} }, stock: undefined }, /stock es ilimitado/],
    ["not classified yet", { history: [day] }, /sin clasificar/],
  ] as Array<[string, Partial<VariantDetail>, RegExp]>)("without a category: %s", async (_name, over, reason) => {
    show(over);
    expect((await screen.findByText(/^Sin previsión estadística/)).textContent).toMatch(reason);
  });
});

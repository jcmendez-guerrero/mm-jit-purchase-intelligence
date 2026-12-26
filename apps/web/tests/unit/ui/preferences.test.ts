// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";
import { APPEARANCE_KEY, DENSITY_KEY, NAV_KEY, createPreferencesStore, tableKey } from "../../../src/ui/usePreferences";

/** T004 — contracts/ui-contracts.md §3: two keys, validated values, defaults, nothing else stored. */

beforeEach(() => localStorage.clear());

describe("preference store", () => {
  it("uses the documented keys", () => {
    expect(APPEARANCE_KEY).toBe("mmi.ui.appearance");
    expect(DENSITY_KEY).toBe("mmi.ui.density");
  });

  it("defaults to system appearance and comfortable density", () => {
    const store = createPreferencesStore(localStorage);
    expect(store.get()).toEqual({ appearance: "system", density: "comfortable", nav: "expanded" });
  });

  it("falls back to defaults for invalid stored values", () => {
    localStorage.setItem(APPEARANCE_KEY, "purple");
    localStorage.setItem(DENSITY_KEY, "tiny");
    expect(createPreferencesStore(localStorage).get()).toEqual({ appearance: "system", density: "comfortable", nav: "expanded" });
  });

  it("reads valid stored values", () => {
    localStorage.setItem(APPEARANCE_KEY, "dark");
    localStorage.setItem(DENSITY_KEY, "compact");
    expect(createPreferencesStore(localStorage).get()).toEqual({ appearance: "dark", density: "compact", nav: "expanded" });
  });

  it("persists changes, notifies subscribers and ignores invalid values", () => {
    const store = createPreferencesStore(localStorage);
    const seen = vi.fn();
    const off = store.subscribe(seen);
    store.setAppearance("light");
    store.setDensity("compact");
    // @ts-expect-error invalid on purpose
    store.setAppearance("neon");
    expect(localStorage.getItem(APPEARANCE_KEY)).toBe("light");
    expect(localStorage.getItem(DENSITY_KEY)).toBe("compact");
    expect(seen).toHaveBeenCalledTimes(2);
    off();
    store.setDensity("comfortable");
    expect(seen).toHaveBeenCalledTimes(2);
  });

  it("writes no other storage keys", () => {
    const store = createPreferencesStore(localStorage);
    store.setAppearance("dark");
    store.setDensity("compact");
    expect(Object.keys(localStorage).sort()).toEqual([APPEARANCE_KEY, DENSITY_KEY].sort());
  });

  it("keeps working when storage is unavailable", () => {
    const broken = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } } as unknown as Storage;
    const store = createPreferencesStore(broken);
    expect(store.get().appearance).toBe("system");
    store.setAppearance("dark");
    expect(store.get().appearance).toBe("dark");
  });

  it("keeps the navigation state and ignores a damaged one (feature 023)", () => {
    expect(NAV_KEY).toBe("mmi.ui.nav");
    localStorage.setItem(NAV_KEY, "sideways");
    const store = createPreferencesStore(localStorage);
    expect(store.get().nav).toBe("expanded");
    store.setNav("collapsed");
    expect(localStorage.getItem(NAV_KEY)).toBe("collapsed");
    expect(createPreferencesStore(localStorage).get().nav).toBe("collapsed");
  });

  it("keeps hidden columns and page size per table, never hiding the identifying column", () => {
    const store = createPreferencesStore(localStorage);
    expect(store.getTable("costes")).toEqual({ hidden: [], size: 50 });
    store.setTable("costes", { hidden: ["sku", "supplier"], size: 100 }, "sku");
    expect(store.getTable("costes")).toEqual({ hidden: ["supplier"], size: 100 });
    expect(store.getTable("alertas")).toEqual({ hidden: [], size: 50 });
    expect(createPreferencesStore(localStorage).getTable("costes")).toEqual({ hidden: ["supplier"], size: 100 });
    expect(Object.keys(localStorage)).toEqual([tableKey("costes")]);
  });

  it.each(["{", "null", "[]", '{"hidden":"x","size":7}', '{"hidden":[1],"size":"50"}'])("a damaged table preference %s gives the default", (raw) => {
    localStorage.setItem(tableKey("costes"), raw);
    expect(createPreferencesStore(localStorage).getTable("costes")).toEqual({ hidden: [], size: 50 });
  });
});

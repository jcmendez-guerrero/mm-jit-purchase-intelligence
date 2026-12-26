import { describe, expect, it } from "vitest";
import type { Indicator } from "../../src/api/client";
import { ageInDays, daysBefore, forecastStats, noFilterMatches, periodFor, trendPoints, trendStats } from "../../src/features/dashboard/dashboardModel";

const today = new Date(Date.UTC(2026, 10, 9, 15));

describe("dashboard model", () => {
  it("counts whole days and never goes negative", () => {
    expect(ageInDays("2026-11-09", today)).toBe(0);
    expect(ageInDays("2026-11-06", today)).toBe(3);
    expect(ageInDays("2026-11-20", today)).toBe(0);
  });
  it("counts with the day of the shop, already tomorrow in Madrid when it is 23:30 UTC (T125)", () => {
    const late = new Date(Date.UTC(2026, 10, 9, 23, 30));
    expect(periodFor(undefined, undefined, late)).toEqual({ from: "2026-09-12", to: "2026-11-10" });
    expect(ageInDays("2026-11-09", late)).toBe(1);
    expect(daysBefore(1, late)).toBe("2026-11-09");
  });
  it("gives the range shown: the chosen dates, a missing end is today and a missing start is the default span before the end", () => {
    expect(periodFor(undefined, undefined, today)).toEqual({ from: "2026-09-11", to: "2026-11-09" });
    expect(periodFor("2026-10-01", undefined, today)).toEqual({ from: "2026-10-01", to: "2026-11-09" });
    expect(periodFor(undefined, "2026-10-19", today)).toEqual({ from: "2026-08-21", to: "2026-10-19" });
    expect(periodFor("2026-10-10", "2026-10-19", today)).toEqual({ from: "2026-10-10", to: "2026-10-19" });
  });
  it("summarises a trend: total, peak day and span", () => {
    const series = [
      { day: "2026-11-01", actual: 3, censored_rows: 0, kind: "actual_erp" },
      { day: "2026-11-02", actual: 9, censored_rows: 1, kind: "actual_erp" },
      { day: "2026-11-03", actual: 4, censored_rows: 0, kind: "actual_erp" },
    ];
    expect(trendStats(series)).toEqual({ total: 16, max: 9, maxDay: "2026-11-02", days: 3 });
    expect(trendStats([])).toBeNull();
  });
  it("merges actual days and forecast days into one ordered list without mixing them", () => {
    const rows = trendPoints({
      series: [{ day: "2026-11-08", actual: 5, censored_rows: 0, kind: "actual_erp" }, { day: "2026-11-09", actual: 7, censored_rows: 0, kind: "actual_erp" }],
      estimated: [{ day: "2026-11-10", mean: "3.50", upper: "5.00", kind: "forecast" }, { day: "2026-11-11", mean: "3.50", upper: "2.00", kind: "forecast" }],
    });
    expect(rows.map((r) => r.day)).toEqual(["2026-11-08", "2026-11-09", "2026-11-10", "2026-11-11"]);
    expect(rows[1]).toEqual({ day: "2026-11-09", value: "7" });                                  // an actual day carries no forecast
    expect(rows[2]).toEqual({ day: "2026-11-10", value: null, forecast: "3.50", upper: "5.00" });         // a forecast day carries no actual
    expect(rows[3]?.upper).toBe("3.50");                                                           // an inverted upper bound is lifted to the mean
  });
  it("summarises the forecast or says there is none", () => {
    expect(forecastStats([])).toBeNull();
    expect(forecastStats([{ day: "2026-11-10", mean: "3.50", upper: "5.00", kind: "forecast" }, { day: "2026-11-11", mean: "3.50", upper: "5.00", kind: "forecast" }])).toEqual({ mean: 3.5, upper: 5, days: 2 });
  });
});

describe("no match for the filters (feature 014, T022)", () => {
  const ind = (state: Indicator["state"]): Indicator => ({
    key: "demand",
    value: null,
    unit: "units",
    state,
    basis: "erp_sales",
    definition_key: "dashboard.def.demand",
    freshness: { source: "movements", refreshed_at: null, origin: "erp_sync", state: "no_data" },
  });

  it("is true only with active filters and every shown figure having no data", () => {
    expect(noFilterMatches([ind("no_data"), ind("no_data")], 1)).toBe(true);
    expect(noFilterMatches([ind("no_data"), ind("no_data")], 0)).toBe(false);       // nothing filtered: the data is simply missing
    expect(noFilterMatches([ind("no_data"), ind("ok")], 2)).toBe(false);
    expect(noFilterMatches([], 2)).toBe(false);
  });

  it("does not count hidden or failed figures as an empty result", () => {
    expect(noFilterMatches([ind("no_data"), ind("hidden_by_role")], 1)).toBe(true);   // a viewer's hidden money cards do not hide the empty result
    expect(noFilterMatches([ind("no_data"), ind("error")], 1)).toBe(false);          // a failing source is an error, not an empty result
    expect(noFilterMatches([ind("hidden_by_role")], 1)).toBe(false);
  });
});

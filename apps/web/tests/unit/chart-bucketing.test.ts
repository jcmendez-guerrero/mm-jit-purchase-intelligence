import { describe, expect, it } from "vitest";
import { autoGrain, daysBetween, groupPoints, type SeriesPoint } from "../../src/features/dashboard/charts/bucketing";

/** T071 — grouping never hides a peak, a low or a stockout, and a day without data is a gap. */

let seed = 7;
const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const num = (v: string | null) => (v === null ? NaN : Number(v));

describe("chart grouping", () => {
  it("keeps the lowest and highest day and every stockout, for any series and grouping", () => {
    for (let run = 0; run < 30; run++) {
      const days = daysBetween("2023-12-20", "2026-12-20").slice(0, 20 + Math.floor(random() * 1000));
      const points: SeriesPoint[] = days.filter(() => random() > 0.2).map((day) => ({ day, value: String(Math.floor(random() * 500)), stockout: random() > 0.95 }));
      if (points.length === 0) continue;
      const values = points.map((p) => Number(p.value));
      for (const grain of ["day", "week", "month"] as const) {
        const groups = groupPoints(points, days, grain, "mean");
        const filled = groups.filter((g) => g.value !== null);
        expect(Math.min(...filled.map((g) => num(g.low)))).toBe(Math.min(...values));
        expect(Math.max(...filled.map((g) => num(g.high)))).toBe(Math.max(...values));
        expect(groups.reduce((n, g) => n + g.stockout_days, 0)).toBe(points.filter((p) => p.stockout).length);
        expect(groups.reduce((n, g) => n + g.days_with_data, 0)).toBe(points.length);
        expect([groups[0]!.from, groups[groups.length - 1]!.to]).toEqual([days[0], days[days.length - 1]]);
      }
    }
  });

  it("shows a day without data as a gap, never as zero", () => {
    const groups = groupPoints([{ day: "2026-11-02", value: "4" }, { day: "2026-11-04", value: "6" }], daysBetween("2026-11-02", "2026-11-04"), "day", "mean");
    expect(groups.map((g) => g.value)).toEqual(["4", null, "6"]);
  });

  it("starts weeks on Monday and months on the first, cut at the ends of the period", () => {
    const days = daysBetween("2026-11-04", "2026-12-02");
    expect(groupPoints([], days, "week", "mean").map((g) => g.from)).toEqual(["2026-11-04", "2026-11-09", "2026-11-16", "2026-11-23", "2026-11-30"]);
    expect(groupPoints([], days, "month", "mean").map((g) => [g.from, g.to])).toEqual([["2026-11-04", "2026-11-30"], ["2026-12-01", "2026-12-02"]]);
  });

  it("averages demand and keeps the last stock value as the decimal text it came in", () => {
    const points = [{ day: "2026-11-02", value: "10.10" }, { day: "2026-11-03", value: "9007199254740993.10" }];
    const [stock] = groupPoints(points, daysBetween("2026-11-02", "2026-11-08"), "week", "last");
    expect([stock!.value, stock!.low, stock!.high]).toEqual(["9007199254740993.10", "10.10", "9007199254740993.10"]);
    const [demand] = groupPoints([{ day: "2026-11-02", value: "1" }, { day: "2026-11-03", value: "2" }], daysBetween("2026-11-02", "2026-11-08"), "week", "mean");
    expect(demand!.value).toBe("1.5");
  });

  it("shows the mean forecast and the highest upper bound of a group", () => {
    const [g] = groupPoints([{ day: "2026-11-02", value: null, forecast: "2", upper: "5" }, { day: "2026-11-03", value: null, forecast: "4", upper: "9" }], daysBetween("2026-11-02", "2026-11-03"), "week", "mean");
    expect([g!.value, g!.forecast, g!.upper]).toEqual([null, "3", "9"]);
  });

  it("chooses days, weeks or months by the length of the period", () => {
    expect([92, 93, 731, 732].map(autoGrain)).toEqual(["day", "week", "week", "month"]);
  });
});

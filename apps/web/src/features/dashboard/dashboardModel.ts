import type { DashTrend, Indicator } from "../../api/client";
import type { SeriesPoint } from "./charts/bucketing";

export const DEFAULT_DAYS = 60;

/** The shop's day, as the services count it. */
export const todayInMadrid = (now: Date = new Date()): string => new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Madrid", year: "numeric", month: "2-digit", day: "2-digit" }).format(now);
const minusDays = (day: string, days: number): string => new Date(Date.parse(`${day}T00:00:00Z`) - days * 86_400_000).toISOString().slice(0, 10);

/** Whole days between the figures' day and today (Madrid); never negative. */
export function ageInDays(day: string, today: Date = new Date()): number {
  return Math.max(0, Math.round((Date.parse(todayInMadrid(today)) - Date.parse(day)) / 86_400_000));
}

export const daysBefore = (days: number, today: Date = new Date()): string => minusDays(todayInMadrid(today), days);

/** True when filters are active and every figure that is shown has no data: the combination matches nothing. Hidden figures are left out; a failing figure means "error", not "empty". */
export function noFilterMatches(indicators: readonly Pick<Indicator, "state">[], activeFilters: number): boolean {
  if (activeFilters === 0) return false;
  const shown = indicators.filter((i) => i.state !== "hidden_by_role");
  return shown.length > 0 && shown.every((i) => i.state === "no_data");
}

export interface TrendStats {
  total: number;
  max: number;
  maxDay: string;
  days: number;
}

export function trendStats(series: DashTrend["series"]): TrendStats | null {
  if (series.length === 0) return null;
  let best = series[0]!;
  let total = 0;
  for (const p of series) {
    total += p.actual;
    if (p.actual > best.actual) best = p;
  }
  return { total, max: best.actual, maxDay: best.day, days: series.length };
}

/** Column heading for the figure shown next to each product in a drill-down. */
export const figureColumnKey = (kind: string): string =>
  ({ inventory_value: "dashboard.drill.col.value", coverage: "dashboard.drill.col.days", trend_day: "dashboard.drill.col.units", abc_xyz: "dashboard.drill.col.value", capital: "dashboard.drill.col.value", expiry_band: "dashboard.drill.col.value", demand: "dashboard.drill.col.units", forecast: "dashboard.drill.col.units" })[kind] ?? "dashboard.drill.col.value";

/** One point per day: actual ERP demand for past days, the forecast for coming days. The two series are never added or blended. */
export function trendPoints(trend: Pick<DashTrend, "series" | "estimated">): SeriesPoint[] {
  const byDay = new Map<string, SeriesPoint>();
  for (const p of trend.series) byDay.set(p.day, { day: p.day, value: String(p.actual), ...(p.censored_rows > 0 ? { stockout: true } : {}) });
  for (const p of trend.estimated) byDay.set(p.day, { ...(byDay.get(p.day) ?? { day: p.day, value: null }), forecast: p.mean, upper: Number(p.upper) < Number(p.mean) ? p.mean : p.upper });
  return [...byDay.values()].sort((a, b) => a.day.localeCompare(b.day));
}

export interface ForecastStats {
  mean: number;
  upper: number;
  days: number;
}

export function forecastStats(estimated: DashTrend["estimated"]): ForecastStats | null {
  const first = estimated[0];
  if (!first) return null;
  return { mean: Number(first.mean), upper: Math.max(Number(first.upper), Number(first.mean)), days: estimated.length };
}

/** The range the dashboard shows: the chosen dates, with a missing end filled by today (Madrid) and a missing start by the default span before the end. */
export function periodFor(from?: string, to?: string, today: Date = new Date()): { from: string; to: string } {
  const end = to ?? todayInMadrid(today);
  const start = from ?? minusDays(end, DEFAULT_DAYS - 1);
  return { from: start, to: end };
}

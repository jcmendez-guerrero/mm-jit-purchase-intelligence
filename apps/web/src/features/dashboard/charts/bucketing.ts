/** Grouping of daily points for the time charts (data-model.md, chart point and group). Values stay decimal text; numbers only position the marks. */

export type Grain = "day" | "week" | "month";
export interface SeriesPoint {
  day: string; // ISO date
  value: string | null;
  stockout?: boolean;
  forecast?: string;
  upper?: string;
}
export interface ChartGroup {
  from: string;
  to: string;
  value: string | null;
  low: string | null;
  high: string | null;
  days_with_data: number;
  stockout_days: number;
  forecast: string | null;
  upper: string | null;
}

const DAY_MS = 86_400_000;
const time = (day: string) => Date.parse(`${day}T00:00:00Z`);
const iso = (ms: number) => new Date(ms).toISOString().slice(0, 10);

/** Every day from the first to the last, both included. */
export function daysBetween(first: string, last: string): string[] {
  return Array.from({ length: Math.round((time(last) - time(first)) / DAY_MS) + 1 }, (_, i) => iso(time(first) + i * DAY_MS));
}

export const MAX_DAILY = 366;
export const autoGrain = (days: number): Grain => (days <= 92 ? "day" : days <= 731 ? "week" : "month");

function groupStart(day: string, grain: Grain): string {
  if (grain === "month") return `${day.slice(0, 7)}-01`;
  if (grain === "week") return iso(time(day) - ((new Date(time(day)).getUTCDay() + 6) % 7) * DAY_MS);      // weeks start on Monday
  return day;
}

const extreme = (values: string[], pick: (a: number, b: number) => boolean): string | null =>
  values.reduce<string | null>((best, v) => (best === null || pick(Number(v), Number(best)) ? v : best), null);
const mean = (values: string[]): string | null => (values.length === 0 ? null : String(values.reduce((sum, v) => sum + Number(v), 0) / values.length));

/** `mean`: a group shows the mean of its days with data. `last`: its last value (stock). A day without data is a gap, never zero. */
export function groupPoints(points: readonly SeriesPoint[], days: readonly string[], grain: Grain, mode: "mean" | "last"): ChartGroup[] {
  const byDay = new Map(points.map((p) => [p.day, p]));
  const groups = new Map<string, string[]>();
  for (const day of days) {
    const start = groupStart(day, grain);
    const members = groups.get(start);
    if (members) members.push(day);
    else groups.set(start, [day]);
  }
  return [...groups.values()].map((members) => {
    const found = members.flatMap((d) => byDay.get(d) ?? []);
    const values = found.flatMap((p) => (p.value === null ? [] : [p.value]));
    return {
      from: members[0]!,
      to: members[members.length - 1]!,
      value: values.length === 1 || mode === "last" ? (values[values.length - 1] ?? null) : mean(values),
      low: extreme(values, (a, b) => a < b),
      high: extreme(values, (a, b) => a > b),
      days_with_data: values.length,
      stockout_days: found.filter((p) => p.stockout).length,
      forecast: mean(found.flatMap((p) => p.forecast ?? [])),
      upper: extreme(found.flatMap((p) => p.upper ?? []), (a, b) => a > b),
    };
  });
}

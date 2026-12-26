export const STALE_AFTER_HOURS = 36;                 // default only; the console reads the configured limit (admin thresholds)
export const REPORT_OVERDUE_HOURS = 30;              // a collection reports every night; the same limit as inventory-service (feature 023)

export function ageHours(iso: string | null, now: Date): number | null {
  if (!iso) return null;
  const t = Date.parse(iso.length === 10 ? `${iso}T00:00:00Z` : iso);
  return Number.isNaN(t) ? null : Math.max(0, (now.getTime() - t) / 3_600_000);
}

export type Freshness = "fresh" | "stale" | "none";

export function freshness(iso: string | null, now: Date, limitHours: number = STALE_AFTER_HOURS): Freshness {
  const h = ageHours(iso, now);
  if (h === null) return "none";
  return h > limitHours ? "stale" : "fresh";
}

/** Only a failed job can be re-run; the service enforces it again. */
export const canRerunJob = (state: string): boolean => state === "failed";


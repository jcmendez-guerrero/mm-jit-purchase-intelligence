import type { DrillRequest } from "../../api/client";
import { formatDate } from "../../i18n/formatters";

/** The open list of products behind a figure, as the address carries it: `detalle=<kind>[.<value>...]`, so a link or the back button returns to it. */
export type Drill = Pick<DrillRequest, "kind" | "abc" | "xyz" | "day" | "band">;

export const DRILL_PARAM = "detalle";
const PLAIN = ["inventory_value", "coverage", "stockout_risk", "expiry_risk", "demand", "forecast", "capital"] as const;
const BANDS = ["expired", "d0_30", "d31_60"] as const;

export const formatDrill = (d: Drill): string => [d.kind, d.abc, d.xyz, d.day, d.band].filter(Boolean).join(".");

/** Null for anything that is not a known list. */
export function parseDrill(raw: string | null): Drill | null {
  const [kind, a = "", b = "", ...rest] = (raw ?? "").split(".");
  if (rest.length > 0) return null;
  if (kind === "abc_xyz") return /^[ABC]$/.test(a) && /^[XYZ]$/.test(b) ? { kind, abc: a, xyz: b } : null;
  if (b) return null;
  if (kind === "trend_day") return /^\d{4}-\d{2}-\d{2}$/.test(a) && !Number.isNaN(Date.parse(a)) ? { kind, day: a } : null;
  const band = BANDS.find((x) => x === a);
  if (kind === "expiry_band") return band ? { kind, band } : null;
  const plain = PLAIN.find((x) => x === kind);
  return plain && !a ? { kind: plain } : null;
}

/** Opens or closes the list: its own table parameters and the open product go with it. */
export function writeDrill(prev: URLSearchParams, drill: Drill | null): URLSearchParams {
  const next = new URLSearchParams(prev);
  for (const key of [...next.keys()]) if (key === DRILL_PARAM || key.startsWith(`${DRILL_PARAM}.`)) next.delete(key);
  if (drill) {
    next.delete("producto");
    next.set(DRILL_PARAM, formatDrill(drill));
  }
  return next;
}

export const drillTitleParams = (d: Drill): Record<string, string> => ({ ...(d.day ? { day: formatDate(`${d.day}T12:00:00`) } : {}), ...(d.abc ? { group: `${d.abc}${d.xyz}` } : {}) });

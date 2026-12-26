import React, { useId, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { formatDate } from "../../../i18n/formatters";
import { useChartColors } from "../../../ui/useChartColors";
import { ChartWithTable } from "../ChartWithTable";
import { todayInMadrid } from "../dashboardModel";
import { autoGrain, daysBetween, groupPoints, MAX_DAILY, type ChartGroup, type Grain, type SeriesPoint } from "./bucketing";
import { PeriodSelector } from "./PeriodSelector";

interface Props {
  title: string;
  summary: string;
  /** At least one point, in date order. */
  points: SeriesPoint[];
  /** What a week or a month shows: the mean of its days, or its last value. */
  mode: "mean" | "last";
  /** Formats a decimal text; `exact` for a single day. */
  format: (value: string, exact: boolean) => string;
  /** Name of the measured series, in the legend, and in the table when `column` does not name it. */
  name: string;
  column?: string;
  today?: string;
  /** Last day asked for: the axis reaches it even when the last points are older. */
  until?: string;
  /** New data is on its way: the chart stays and is marked. */
  updating?: boolean;
  /** Opens the products of a day. */
  onDay?: ((day: string) => void) | undefined;
}

type Series = "value" | "spread" | "forecast" | "band";
const date = (day: string) => formatDate(`${day}T12:00:00`);
const number = (v: string | null) => (v === null ? null : Number(v));

/** A history by days, weeks or months (contracts/ui-patterns.md §6): grouping keeps the lowest and highest day and the stockouts; the table always holds the exact days. Give it a `key` with the filters, so that changing them resets the period. */
export const TimeSeriesChart: React.FC<Props> = ({ title, summary, points, mode, format, name, column = name, today = todayInMadrid(), until, updating, onDay }) => {
  const { t } = useTranslation();
  const colors = useChartColors();
  const grainId = useId();
  const [period, setPeriod] = useState<{ from: string; to: string } | null>(null);
  const [chosen, setChosen] = useState<"auto" | Grain>("auto");
  const [hidden, setHidden] = useState<Series[]>([]);
  const [active, setActive] = useState<string | null>(null);

  const days = useMemo(() => {
    const last = points[points.length - 1]!.day;
    return daysBetween(points[0]!.day, until && until > last ? until : last);
  }, [points, until]);
  const start = period ? Math.max(0, days.indexOf(period.from)) : 0;
  const end = period && days.includes(period.to) ? days.indexOf(period.to) : days.length - 1;
  const shownDays = end - start + 1;
  const grain: Grain = chosen === "auto" || (chosen === "day" && shownDays > MAX_DAILY) ? autoGrain(shownDays) : chosen;
  const groups = useMemo(() => groupPoints(points, days.slice(start, end + 1), grain, mode), [points, days, start, end, grain, mode]);
  const rows = useMemo(
    () => groups.map((g) => ({ from: g.from, group: g, value: number(g.value), spread: g.low === null ? null : [Number(g.low), Number(g.high)], forecast: number(g.forecast), band: g.forecast === null || g.upper === null ? null : [Number(g.forecast), Number(g.upper)] })),
    [groups],
  );
  const visible = points.filter((p) => days[start]! <= p.day && p.day <= days[end]! && (p.value !== null || p.forecast !== undefined));
  const hasForecast = points.some((p) => p.forecast !== undefined);
  const hasStockout = points.some((p) => p.stockout);
  const show = (s: Series) => !hidden.includes(s);
  const now = groups.find((g) => g.from <= today && today <= g.to)?.from;

  const describe = (g: ChartGroup): string => {
    const exact = grain === "day";
    const parts = [
      g.value === null ? (g.forecast === null ? t("dashboard.chart.point.no_data") : null) : `${column}: ${format(g.value, exact)}`,
      !exact && g.low !== null && g.high !== null ? t("dashboard.chart.point.spread", { low: format(g.low, true), high: format(g.high, true) }) : null,
      g.forecast !== null ? t("dashboard.chart.point.forecast", { mean: format(g.forecast, false), upper: g.upper === null ? "—" : format(g.upper, false) }) : null,
      g.stockout_days > 0 ? t("dashboard.chart.point.stockout", { n: g.stockout_days }) : null,
    ].filter(Boolean);
    return `${exact ? date(g.from) : `${date(g.from)} – ${date(g.to)}`}. ${parts.join("; ")}.`;
  };
  const at = groups.findIndex((g) => g.from === active);
  const current = at >= 0 ? groups[at] : undefined;
  const openDay = (g: ChartGroup | undefined) => {
    if (onDay && g && grain === "day" && g.value !== null) onDay(g.from);
  };
  const onKeyDown = (e: React.KeyboardEvent) => {
    const last = groups.length - 1;
    const next = { ArrowRight: Math.min(last, at + 1), ArrowLeft: at < 0 ? last : Math.max(0, at - 1), Home: 0, End: last }[e.key];
    if (next !== undefined) {
      e.preventDefault();
      setActive(groups[next]!.from);
    } else if (e.key === "Enter") openDay(current);
  };

  const legend: Array<{ id: Series; label: string }> = [
    { id: "value", label: name },
    ...(grain !== "day" ? [{ id: "spread" as const, label: t("dashboard.chart.legend_spread") }] : []),
    ...(hasForecast ? [{ id: "forecast" as const, label: t("dashboard.chart.legend_forecast") }, { id: "band" as const, label: t("dashboard.chart.legend_band") }] : []),
  ];

  /** Marks the days with a stockout, and a value with a gap on both sides, which a line cannot show. */
  const dot = ({ cx, cy, index }: { cx?: number; cy?: number; index?: number }) => {
    const i = index ?? 0;
    const alone = rows[i]?.value != null && rows[i - 1]?.value == null && rows[i + 1]?.value == null;
    if (cx === undefined || cy == null) return <g key={i} />;
    if (groups[i]?.stockout_days) return <path key={i} d={`M${cx - 4},${cy - 4}l8,8m0,-8l-8,8`} stroke={colors.primary} strokeWidth={2} fill="none" />;
    return alone ? <circle key={i} cx={cx} cy={cy} r={3} fill={colors.primary} /> : <g key={i} />;
  };

  return (
    <ChartWithTable
      title={title}
      summary={summary}
      columns={[t("dashboard.chart.col.day"), column, ...(hasForecast ? [t("dashboard.chart.col.forecast"), t("dashboard.chart.col.upper")] : []), ...(hasStockout ? [t("dashboard.chart.col.stockout")] : [])]}
      rows={visible.map((p) => [date(p.day), p.value === null ? "—" : format(p.value, true), ...(hasForecast ? [p.forecast === undefined ? "—" : format(p.forecast, false), p.upper === undefined ? "—" : format(p.upper, false)] : []), ...(hasStockout ? [p.stockout ? t("dashboard.chart.stockout_yes") : ""] : [])])}
      rowAction={onDay ? (i) => {
        const p = visible[i];
        return { label: p && p.value !== null ? t("dashboard.drill.day_action", { day: date(p.day) }) : "", onClick: () => p && onDay(p.day) };
      } : undefined}
      box={{ role: "application", "aria-label": title, tabIndex: 0, onKeyDown, "aria-busy": updating ?? false, "aria-describedby": `${grainId}-help` }}
      controls={
        <>
          <PeriodSelector days={days} start={start} end={end} onChange={(a, b) => setPeriod(a === 0 && b === days.length - 1 ? null : { from: days[a]!, to: days[b]! })} />
          <div className="mmi-chart-controls">
            <div className="mmi-filterbar__field">
              <label htmlFor={grainId}>{t("dashboard.chart.grain.label")}</label>
              <select id={grainId} value={chosen === "day" && grain !== "day" ? "auto" : chosen} onChange={(e) => setChosen(e.target.value as typeof chosen)}>
                {(["auto", "day", "week", "month"] as const).map((g) => (
                  <option key={g} value={g} disabled={g === "day" && shownDays > MAX_DAILY}>
                    {t(`dashboard.chart.grain.${g}`)}
                  </option>
                ))}
              </select>
            </div>
            <ul className="mmi-legend" aria-label={t("dashboard.chart.legend")}>
              {legend.map((s) => (
                <li key={s.id}>
                  <button type="button" className={`mmi-legend__item mmi-legend__item--${s.id}`} aria-pressed={show(s.id)} onClick={() => setHidden((h) => (h.includes(s.id) ? h.filter((x) => x !== s.id) : [...h, s.id]))}>
                    {s.label}
                  </button>
                </li>
              ))}
              {hasStockout && <li className="mmi-legend__note">× {t("dashboard.chart.legend_stockout")}</li>}
            </ul>
          </div>
          <p className="mmi-muted">{t(`dashboard.chart.grouping.${grain === "day" ? "day" : `${mode}_${grain}`}`)}</p>
        </>
      }
      footer={
        <>
          <p id={`${grainId}-help`} className="mmi-visually-hidden">{t("dashboard.chart.keys")}</p>
          <p className="mmi-chart-point" aria-live="polite">{current ? describe(current) : ""}</p>
        </>
      }
    >
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={rows} onClick={(s) => openDay(groups.find((g) => g.from === s?.activeLabel))}>
          <CartesianGrid strokeDasharray="3 3" stroke={colors.grid} />
          <XAxis dataKey="from" tickFormatter={date} minTickGap={24} />
          <YAxis allowDecimals={mode === "last"} width={mode === "last" ? 90 : 48} {...(mode === "last" ? { tickFormatter: (v: number) => format(String(v), false) } : {})} />
          <Tooltip isAnimationActive={false} content={({ active: on, payload }) => (on && payload?.[0] ? <div className="mmi-chart-tip">{describe((payload[0].payload as { group: ChartGroup }).group)}</div> : null)} />
          {grain !== "day" && show("spread") && <Area dataKey="spread" fill={colors.primary} fillOpacity={0.15} stroke="none" isAnimationActive={false} />}
          {hasForecast && show("band") && <Area dataKey="band" fill={colors.secondary} fillOpacity={0.25} stroke="none" isAnimationActive={false} />}
          {show("value") && <Line dataKey="value" stroke={colors.primary} strokeWidth={2} dot={dot} isAnimationActive={false} />}
          {hasForecast && show("forecast") && <Line dataKey="forecast" stroke={colors.secondary} strokeWidth={2} strokeDasharray="6 4" dot={false} isAnimationActive={false} />}
          {now && <ReferenceLine x={now} stroke={colors.secondary} label={{ value: t("dashboard.chart.today"), position: "insideTopLeft", fill: colors.secondary }} />}
          {current && <ReferenceLine x={current.from} stroke={colors.primary} strokeDasharray="2 2" />}
        </ComposedChart>
      </ResponsiveContainer>
    </ChartWithTable>
  );
};

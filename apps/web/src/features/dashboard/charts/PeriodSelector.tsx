import React, { useId } from "react";
import { useTranslation } from "react-i18next";
import { formatDate } from "../../../i18n/formatters";
import { Button } from "../../../ui/Button";

interface Props {
  days: readonly string[];
  /** Positions in `days`, both included. */
  start: number;
  end: number;
  onChange: (start: number, end: number) => void;
}

/** The visible period of a time chart: two native range inputs, so mouse, touch and keyboard work without more code. */
export const PeriodSelector: React.FC<Props> = ({ days, start, end, onChange }) => {
  const { t } = useTranslation();
  const id = useId();
  const last = days.length - 1;
  const input = (which: "from" | "to", at: number, change: (n: number) => void) => (
    <div className="mmi-period__end">
      <label htmlFor={`${id}-${which}`}>
        {t(`dashboard.chart.period.${which}`)} <span aria-hidden="true">{formatDate(`${days[at]}T12:00:00`)}</span>
      </label>
      <input id={`${id}-${which}`} type="range" aria-label={t(`dashboard.chart.period.${which}`)} aria-valuetext={formatDate(`${days[at]}T12:00:00`)} min={0} max={last} value={at} onChange={(e) => change(Number(e.target.value))} />
    </div>
  );
  return (
    <div className="mmi-period">
      {input("from", start, (n) => onChange(Math.min(n, end), end))}
      {input("to", end, (n) => onChange(start, Math.max(n, start)))}
      <Button variant="quiet" small disabled={start === 0 && end === last} onClick={() => onChange(0, last)}>
        {t("dashboard.chart.period.all")}
      </Button>
    </div>
  );
};

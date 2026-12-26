import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "../../ui/Button";
import { DataTable, type Column } from "../../ui/DataTable";

interface Props {
  title: string;
  summary: string;
  columns: string[];
  rows: Array<Array<string | number>>;
  rowAction?: ((rowIndex: number) => { label: string; onClick: () => void }) | undefined;   // drill-down from a table row (keyboard path)
  /** Shown above the chart and the table alike, for example the period. */
  controls?: React.ReactNode;
  footer?: React.ReactNode;
  /** Attributes of the area around the chart, for a chart that takes the keyboard or is being updated. */
  box?: React.HTMLAttributes<HTMLDivElement> | undefined;
  /** The drawing itself takes the keyboard, so it cannot be one flat image. */
  readable?: boolean;
  children: React.ReactNode;
}

type Row = { cells: Array<string | number>; at: number };

/** Every chart has a text summary and a table alternative reachable by keyboard (FR-009). */
export const ChartWithTable: React.FC<Props> = ({ title, summary, columns, rows, rowAction, controls, footer, box, readable = false, children }) => {
  const { t } = useTranslation();
  const [asTable, setAsTable] = useState(false);
  return (
    <figure className="mmi-m-0" aria-label={title}>
      <figcaption>
        <h3>{title}</h3>
        <p className="mmi-muted">{summary}</p>
        <Button variant="secondary" small aria-pressed={asTable} onClick={() => setAsTable(!asTable)}>
          {asTable ? t("dashboard.chart.chart_toggle") : t("dashboard.chart.table_toggle")}
        </Button>
      </figcaption>
      {controls}
      {asTable ? (
        <DataTable<Row>
          id="grafico"
          ariaLabel={title}
          hideToolbar
          rows={rows.map((cells, at) => ({ cells, at }))}
          rowKey={(r) => r.at}
          columns={[
            ...columns.map((header, i): Column<Row> => ({ id: String(i), header, cell: (r) => r.cells[i], ...(i > 0 ? { align: "end" as const } : {}) })),
            ...(rowAction ? [{ id: "actions", header: t("common.actions"), cell: (r: Row) => {
              const action = rowAction(r.at);
              return action.label !== "" && <Button variant="secondary" small onClick={action.onClick}>{action.label}</Button>;
            } }] : []),
          ]}
        />
      ) : (
        <>
          <div {...box}>
            <div className="mmi-chart-box" role={readable ? "group" : "img"} aria-label={summary}>
              {children}
            </div>
          </div>
          {footer}
        </>
      )}
    </figure>
  );
};

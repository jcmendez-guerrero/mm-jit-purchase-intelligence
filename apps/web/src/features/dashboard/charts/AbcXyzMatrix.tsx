import React from "react";
import { useTranslation } from "react-i18next";
import { formatCurrencyEUR, formatNumber } from "../../../i18n/formatters";

interface Props {
  cells: Array<{ abc: string; xyz: string; variant_count: number; value?: string }>;
  onOpen: (abc: string, xyz: string) => void;
}

/** ABC by XYZ as a table of nine buttons: the number of products and, for roles with cost access, their value (contracts/ui-patterns.md §6). */
export const AbcXyzMatrix: React.FC<Props> = ({ cells, onOpen }) => {
  const { t } = useTranslation();
  return (
    <table className="mmi-matrix" aria-label={t("dashboard.chart.abc")}>
      <thead>
        <tr>
          <th scope="col">{t("dashboard.chart.abc_corner")}</th>
          {["X", "Y", "Z"].map((xyz) => (
            <th key={xyz} scope="col">
              {xyz}
              <span className="mmi-matrix__hint">{t(`dashboard.chart.xyz.${xyz}`)}</span>
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {["A", "B", "C"].map((abc) => (
          <tr key={abc}>
            <th scope="row">
              {abc}
              <span className="mmi-matrix__hint">{t(`dashboard.chart.abc.${abc}`)}</span>
            </th>
            {["X", "Y", "Z"].map((xyz) => {
              const cell = cells.find((c) => c.abc === abc && c.xyz === xyz);
              return (
                <td key={xyz}>
                  <button type="button" className="mmi-matrix__cell" title={t("dashboard.drill.group_action", { group: `${abc}${xyz}` })} onClick={() => onOpen(abc, xyz)}>
                    <span className="mmi-visually-hidden">{t("dashboard.drill.group_action", { group: `${abc}${xyz}` })}: </span>
                    <strong>{formatNumber(cell?.variant_count ?? 0)}</strong>
                    {cell?.value !== undefined && <span>{formatCurrencyEUR(cell.value)}</span>}
                  </button>
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
};

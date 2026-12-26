import React from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { formatCurrencyEUR, formatDateTime, formatPercent } from "../../i18n/formatters";
import { FigureCard } from "../../ui/FigureCard";
import { renderScreenState } from "../../ui/ScreenState";
import { useScreenLoad } from "../../ui/useScreenLoad";

const loadSummary = () => api.getOpsSummary();

/** Backup and Azure spend against the shared budget. A missing or old figure is said so, never shown as current. */
export const OpsCards: React.FC = () => {
  const { t } = useTranslation();
  const screen = useScreenLoad(loadSummary);
  const data = screen.data;
  if (screen.state === "error" || screen.state === "refused") return renderScreenState(screen);
  const backup = data?.backup.ok ? data.backup.data : null;
  const cost = data?.cost.ok ? data.cost.data : null;
  const missing = data ? <p role="status">{t("admin.ops.unavailable")}</p> : null;
  return (
    <div className="mmi-figures" aria-busy={data === null}>
      <FigureCard label={t("admin.ops.backup")} icon="check" value={backup?.last_success_at ? formatDateTime(backup.last_success_at) : "—"}>
        {!backup ? missing : (
          <>
            <p role={backup.old ? "alert" : "status"}>{t(!backup.last_success_at ? "admin.ops.backup_none" : backup.old ? "admin.ops.backup_old" : "admin.ops.backup_ok")}</p>
            <p className="mmi-figure__note">{backup.last_restore_drill_at ? t("admin.ops.drill_last", { when: formatDateTime(backup.last_restore_drill_at) }) : t("admin.ops.drill_none")}</p>
            {backup.stale_snapshot && <p role="alert">{t("admin.ops.snapshot_stale")}</p>}
            <p className="mmi-figure__note">{t("admin.ops.captured", { when: formatDateTime(backup.captured_at) })}</p>
          </>
        )}
      </FigureCard>
      <FigureCard
        label={t("admin.ops.cost")}
        icon="costs"
        value={cost ? formatCurrencyEUR(cost.month_to_date) : "—"}
        progress={cost ? { ratio: Number(cost.projected_pct) / 100, text: t("admin.ops.cost_text", { mtd: formatCurrencyEUR(cost.month_to_date), projected: formatCurrencyEUR(cost.projected), budget: formatCurrencyEUR(cost.budget), pct: formatPercent(Number(cost.projected_pct) / 100, 1, 0) }) } : undefined}
      >
        {!cost ? missing : (
          <>
            <p role={cost.level === "ok" ? "status" : "alert"}><strong>{t(`admin.ops.cost_level.${cost.level}`)}</strong></p>
            {cost.projection_is_estimate && <p className="mmi-figure__note">{t("admin.ops.cost_estimate")}</p>}
            {cost.stale_snapshot && <p role="alert">{t("admin.ops.snapshot_stale")}</p>}
            <p className="mmi-figure__note">{t("admin.ops.captured", { when: formatDateTime(cost.captured_at) })}</p>
          </>
        )}
      </FigureCard>
    </div>
  );
};

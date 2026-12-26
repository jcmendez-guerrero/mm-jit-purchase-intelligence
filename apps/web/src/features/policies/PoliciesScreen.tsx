import React, { useCallback } from "react";
import { useTranslation } from "react-i18next";
import { api, type PolicyConsole } from "../../api/client";
import { RouteTabs } from "../../app/RouteTabs";
import { DemandSection } from "./DemandSection";
import { ForecastSection } from "./ForecastSection";
import { PolicyAudit } from "./PolicyAudit";
import { PurchasingSection } from "./PurchasingSection";
import { SafetyStockSection } from "./SafetyStockSection";
import { ErrorState } from "../../ui/ErrorState";
import { renderScreenState } from "../../ui/ScreenState";
import { useScreenLoad } from "../../ui/useScreenLoad";
import { Card } from "../../ui/Card";

interface Props {
  userRoles: string[];
}

interface SectionProps<S extends keyof PolicyConsole> {
  section: S;
  children: (data: NonNullable<PolicyConsole[S]["data"]>, reload: () => void) => React.ReactNode;
}

/** One tab's own data: it loads, fails and is retried without touching the other tabs. */
function ConsoleSection<S extends keyof PolicyConsole>({ section, children }: SectionProps<S>) {
  const { t } = useTranslation();
  const screen = useScreenLoad(useCallback(() => api.getPolicyConsole(section), [section]));
  const reload = () => void screen.retry();
  const state = renderScreenState(screen, { skeletonLines: 4 });
  if (state) return <>{state}</>;
  const answer: PolicyConsole[S] | undefined = screen.data?.[section];
  if (!answer?.ok || !answer.data) return <ErrorState hint={t("policies.section_unavailable")} onRetry={reload} />;
  return <>{children(answer.data as NonNullable<PolicyConsole[S]["data"]>, reload)}</>;
}

export const PoliciesScreen: React.FC<Props> = ({ userRoles }) => {
  const { t } = useTranslation();
  return (
    <section aria-labelledby="policies-title">
      <h2 id="policies-title" className="mmi-visually-hidden">{t("policies.title")}</h2>
      <RouteTabs screen="configuracion" userRoles={userRoles}>
        {(tab) => (
          <Card as="div">
            {tab === "compras" && (
              <ConsoleSection section="purchasing">
                {(d, reload) => (
                  <PurchasingSection roles={userRoles} policies={d.policies} weeklyBudget={d.weekly_budget} weeklyBudgetRevision={d.weekly_budget_revision} orphaned={d.orphaned} onChanged={reload} />
                )}
              </ConsoleSection>
            )}
            {tab === "stock-seguridad" && <SafetyStockSection roles={userRoles} />}
            {tab === "demanda" && (
              <ConsoleSection section="demand">{(d, reload) => <DemandSection roles={userRoles} exclusions={d.exclusions} rules={d.rules} onChanged={reload} />}</ConsoleSection>
            )}
            {tab === "prevision" && (
              <ConsoleSection section="forecast">{(d, reload) => <ForecastSection roles={userRoles} parameters={d.parameters} onChanged={reload} />}</ConsoleSection>
            )}
            {tab === "auditoria" && <PolicyAudit />}
          </Card>
        )}
      </RouteTabs>
    </section>
  );
};

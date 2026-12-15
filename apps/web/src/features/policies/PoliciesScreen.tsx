import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../../api/client";
import { DemandSection } from "./DemandSection";
import { ForecastSection } from "./ForecastSection";
import { PolicyAudit } from "./PolicyAudit";
import { PurchasingSection } from "./PurchasingSection";
import { SafetyStockSection } from "./SafetyStockSection";
import { Button } from "../../ui/Button";
import { renderScreenState } from "../../ui/ScreenState";
import { useScreenLoad } from "../../ui/useScreenLoad";
import { Card } from "../../ui/Card";

interface Props {
  userRoles: string[];
}

type Tab = "purchasing" | "safety" | "demand" | "forecast" | "audit";
const TABS: Tab[] = ["purchasing", "safety", "demand", "forecast", "audit"];
const loadConsole = () => api.getPolicyConsole();

export const PoliciesScreen: React.FC<Props> = ({ userRoles }) => {
  const { t } = useTranslation();
  const [tab, setTab] = useState<Tab>("purchasing");
  const screen = useScreenLoad(loadConsole);
  const data = screen.data;
  const load = screen.retry;

  const unavailable = <p role="alert">{t("policies.section_unavailable")}</p>;

  return (
    <section aria-labelledby="policies-title">
      <Card as="div">
        <h2 id="policies-title">{t("policies.title")}</h2>
        <p className="mmi-muted">{t("policies.subtitle")}</p>
        {renderScreenState(screen, { skeletonLines: 4 }) ?? (data && (
        <div className="mmi-split mmi-split--nav">
        <div className="mmi-split__aside">
        <div role="tablist" aria-label={t("policies.title")} className="mmi-tablist">
          {TABS.filter((id) => id !== "audit" || userRoles.includes("admin")).map((id) => (
            <Button key={id} role="tab" aria-selected={tab === id} variant={tab === id ? "primary" : "secondary"} onClick={() => setTab(id)}>
              {t(`policies.section.${id}`)}
            </Button>
          ))}
        </div>
        </div>
        <div className="mmi-split__main">
          <div role="tabpanel">
            {tab === "purchasing" &&
              (data.purchasing.ok && data.purchasing.data ? (
                <PurchasingSection roles={userRoles} policies={data.purchasing.data.policies} weeklyBudget={data.purchasing.data.weekly_budget}
                                   weeklyBudgetRevision={data.purchasing.data.weekly_budget_revision} orphaned={data.purchasing.data.orphaned} onChanged={() => void load()} />
              ) : (
                unavailable
              ))}
            {tab === "safety" && <SafetyStockSection roles={userRoles} />}
            {tab === "demand" &&
              (data.demand.ok && data.demand.data ? (
                <DemandSection roles={userRoles} exclusions={data.demand.data.exclusions} rules={data.demand.data.rules} onChanged={() => void load()} />
              ) : (
                unavailable
              ))}
            {tab === "audit" && userRoles.includes("admin") && <PolicyAudit />}
            {tab === "forecast" &&
              (data.forecast.ok && data.forecast.data ? <ForecastSection roles={userRoles} parameters={data.forecast.data.parameters} onChanged={() => void load()} /> : unavailable)}
          </div>
        </div>
        </div>
        ))}
      </Card>
    </section>
  );
};

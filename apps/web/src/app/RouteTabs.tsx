import React from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { ScreenState } from "../ui/ScreenState";
import { Tabs } from "../ui/Tabs";
import { NAV_ITEMS, tabsFor } from "./routes";

interface Props {
  /** The screen in NAV_ITEMS that has the tabs; its route is /<screen>/:tab?. */
  screen: string;
  userRoles: readonly string[];
  children: (tab: string) => React.ReactNode;
}

/** Tabs with their own address. No tab in the address opens the first permitted one; an unknown or forbidden one says so. */
export const RouteTabs: React.FC<Props> = ({ screen, userRoles, children }) => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { tab } = useParams();
  const item = NAV_ITEMS.find((i) => i.id === screen)!;
  const permitted = tabsFor(screen, userRoles);
  const first = permitted[0];
  if (!first) return <ScreenState state="no_access" />;
  if (tab === undefined) return <Navigate to={`${item.path}/${first.id}`} replace />;
  if (!permitted.some((x) => x.id === tab)) {
    return (
      <div className="mmi-state">
        <p className="mmi-state__title">{t(item.tabs?.some((x) => x.id === tab) ? "shell.tabs.forbidden" : "shell.tabs.unknown")}</p>
        <Link className="mmi-button mmi-button--secondary" to={`${item.path}/${first.id}`}>
          {t("shell.tabs.first", { tab: t(first.labelKey) })}
        </Link>
      </div>
    );
  }
  return (
    <Tabs label={t(item.labelKey)} tabs={permitted.map((x) => ({ id: x.id, label: t(x.labelKey) }))} selected={tab} onSelect={(id) => navigate(`${item.path}/${id}`)}>
      {children(tab)}
    </Tabs>
  );
};

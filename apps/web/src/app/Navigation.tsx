import React from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router-dom";
import { Icon } from "../ui/Icon";
import { findItem, type NavGroup, type NavItem } from "./routes";

interface Props {
  groups: Array<NavGroup & { items: NavItem[] }>;
  /** Called after a destination is chosen (the drawer closes itself). */
  onNavigate?: () => void;
  id?: string;
}

/** Grouped navigation driven by the registry; the current screen carries aria-current="page" (FR-001). */
export const Navigation: React.FC<Props> = ({ groups, onNavigate, id }) => {
  const { t } = useTranslation();
  const current = findItem(useLocation().pathname);

  return (
    <nav id={id} aria-label={t("a11y.menu")} className="mmi-nav">
      {groups.map((g) => (
        <div key={g.id} className="mmi-nav__group">
          <h2 className="mmi-nav__group-title">{t(g.labelKey)}</h2>
          <ul className="mmi-nav__list">
            {g.items.map((item) => (
              <li key={item.id}>
                <Link to={item.path} className="mmi-nav__link" aria-current={item.id === current?.id ? "page" : undefined} {...(onNavigate ? { onClick: onNavigate } : {})}>
                  <Icon name={item.icon} />
                  <span className="mmi-nav__label">{t(item.labelKey)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
};

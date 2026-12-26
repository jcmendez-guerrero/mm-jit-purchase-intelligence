import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, Outlet, useLocation } from "react-router-dom";
import type { UserSession } from "../api/client";
import { Button } from "../ui/Button";
import { Icon } from "../ui/Icon";
import { PageActionsContext } from "../ui/PageActions";
import { PageHeader } from "../ui/PageHeader";
import { ThemeToggle } from "../ui/ThemeToggle";
import { usePreferences } from "../ui/usePreferences";
import { CommandPalette } from "./CommandPalette";
import { DataStatusBanner } from "./DataStatusBanner";
import { Drawer } from "./Drawer";
import { Navigation } from "./Navigation";
import { DEFAULT_PATH, findItem, groupedItems, itemsFor } from "./routes";

interface Props {
  session: UserSession | null;
  roles: string[];
  sessionExpired: boolean;
  onLogout: () => void;
  /** Optional capabilities the application reports (for example ``localLoad``). */
  features?: string[];
}

/** Layout route: skip link, rail with grouped navigation, top bar, page header and the content outlet. */
export const AppShell: React.FC<Props> = ({ session, roles, sessionExpired, onLogout, features = [] }) => {
  const { t } = useTranslation();
  const location = useLocation();
  const path = location.pathname.replace(/(.)\/+$/, "$1");           // "/propuestas/" is the same page as "/propuestas"
  const item = findItem(path);
  const missing = item?.feature !== undefined && !features.includes(item.feature);
  const below = item ? path.slice(item.path.length).split("/").filter(Boolean).length : 0;
  const ownHeader = missing || below > (item?.tabs ? 1 : 0);        // a page below a screen or a tab (a product) and the one that does not exist have their own heading
  const screenKey = item?.tabs ? item.path : path;     // another tab of the same screen is not another screen
  const { nav, setNav } = usePreferences();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [actionsSlot, setActionsSlot] = useState<HTMLElement | null>(null);
  const slot = React.useMemo(() => ({ element: actionsSlot }), [actionsSlot]);
  const closeDrawer = useCallback(() => setDrawerOpen(false), []);
  const [labelsOff, setLabelsOff] = useState(false);        // Escape closes the name shown beside a collapsed icon (WCAG 1.4.13)
  const labelsOn = () => setLabelsOff(false);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setLabelsOff(true);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  const menuRef = React.useRef<HTMLButtonElement>(null);
  const wasOpen = React.useRef(false);

  useEffect(() => {
    if (wasOpen.current && !drawerOpen) menuRef.current?.focus();
    wasOpen.current = drawerOpen;
  }, [drawerOpen]);

  // After a screen change the heading takes focus so keyboard and screen-reader users start at the top of the new page.
  const shownScreen = React.useRef(screenKey);
  useEffect(() => {
    // Compare paths, not a first-render flag: development mounts effects twice and must not steal focus on load.
    if (shownScreen.current === screenKey) return;
    const fromIndex = shownScreen.current === "/"; // the index redirect to the default screen is not a user's screen change
    shownScreen.current = screenKey;
    if (fromIndex) return;
    const id = requestAnimationFrame(() => {
      const target = document.querySelector<HTMLElement>("#contenido h1") ?? document.getElementById("contenido");
      target?.focus({ preventScroll: true });
    });
    return () => cancelAnimationFrame(id);
  }, [screenKey]);

  useEffect(() => {
    document.title = item ? `${t(item.labelKey)} · ${t("app.title")}` : t("app.title");
  }, [item, t]);

  const groups = groupedItems(roles, features);

  return (
    <div className="mmi-app">
      <a className="mmi-skip-link" href="#contenido">
        {t("shell.skip")}
      </a>

      <aside className={`mmi-rail${labelsOff ? " mmi-rail--labels-off" : ""}`} onMouseOver={labelsOn} onFocus={labelsOn}>
        <div className="mmi-logo-plate">
          <img src="/logo-horizontal.jpg" alt={t("shell.logo_alt")} />
        </div>
        <Link to={DEFAULT_PATH} className="mmi-rail__isotipo" aria-label={t("shell.home")}>
          <img src="/isotipo.png" alt="" />
        </Link>
        <Navigation id="navegacion" groups={groups} />
        <button type="button" className="mmi-nav__toggle" aria-expanded={nav === "expanded"} aria-controls="navegacion" onClick={() => setNav(nav === "expanded" ? "collapsed" : "expanded")}>
          <Icon name={nav === "expanded" ? "chevron-left" : "chevron-right"} />
          <span className="mmi-nav__label">{t(nav === "expanded" ? "shell.nav_collapse" : "shell.nav_expand")}</span>
        </button>
      </aside>

      <Drawer open={drawerOpen} onClose={closeDrawer}>
        <div className="mmi-logo-plate">
          <img src="/logo-horizontal.jpg" alt={t("shell.logo_alt")} />
        </div>
        <Navigation groups={groups} onNavigate={closeDrawer} />
      </Drawer>

      <div className="mmi-main-col">
        <header className="mmi-topbar" aria-label={t("a11y.user_profile")}>
          <button ref={menuRef} type="button" className="mmi-menu-button" aria-label={t("shell.menu_open")} aria-haspopup="dialog" onClick={() => setDrawerOpen(true)}>
            <Icon name="menu" />
          </button>
          <Link to={DEFAULT_PATH} className="mmi-isotipo" aria-label={t("shell.home")}>
            <img src="/isotipo.png" alt="" />
          </Link>
          <span className="mmi-topbar__spacer" />
          <ThemeToggle />
          <CommandPalette items={itemsFor(roles, features)} roles={roles} />
          <div className="mmi-user">
            <Icon name="user" />
            {session ? (
              <>
                <span>{session.name || session.email || t("shell.user_fallback")}</span>
                <span className="mmi-user__roles">{(session.granted_roles ?? session.roles ?? []).map((r) => t(`roles.${r}`, r)).join(", ")}</span>
                <Button variant="quiet" small onClick={onLogout}>
                  <Icon name="logout" />
                  {t("nav.logout")}
                </Button>
              </>
            ) : (
              <span className="mmi-user__roles">{t("shell.not_signed_in")}</span>
            )}
          </div>
        </header>

        <main id="contenido" tabIndex={-1} className="mmi-content">
          {sessionExpired && (
            <div className="mmi-banner" role="alert">
              <Icon name="warning" />
              <div>
                <p className="mmi-banner__title">{t("shell.session_expired.title")}</p>
                <p>{t("shell.session_expired.hint")}</p>
              </div>
            </div>
          )}
          {item && !ownHeader && <PageHeader trail={[t(`nav.group.${item.group}`)]} title={t(item.labelKey)} description={t(item.descriptionKey)} actions={<span ref={setActionsSlot} className="mmi-page-header__slot" />} />}
          {session && item?.erpData && <DataStatusBanner path={item.path} isAdmin={roles.includes("admin")} />}
          <PageActionsContext.Provider value={slot}>
            <Outlet />
          </PageActionsContext.Provider>
        </main>
      </div>
    </div>
  );
};

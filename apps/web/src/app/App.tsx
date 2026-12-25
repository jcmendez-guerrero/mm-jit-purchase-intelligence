import React, { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate, Route, Routes, useSearchParams } from "react-router-dom";
import { api, ApiError, onForbidden, onUnauthorized, UserSession } from "../api/client";
import { AdminStatusScreen } from "../features/admin/AdminStatusScreen";
import { AlertsPanel } from "../features/admin/AlertsPanel";
import { AuditScreen } from "../features/admin/AuditScreen";
import { OpsCards } from "../features/admin/OpsCards";
import { QueuePanel } from "../features/admin/QueuePanel";
import { RolesScreen } from "../features/admin/RolesScreen";
import { CostsScreen } from "../features/costs/CostsScreen";
import { DashboardScreen } from "../features/dashboard/DashboardScreen";
import { SkuDetailPage } from "../features/dashboard/SkuDetailPage";
import { ImportScreen } from "../features/imports/ImportScreen";
import { LocalLoadScreen } from "../features/localload/LocalLoadScreen";
import { PoliciesScreen } from "../features/policies/PoliciesScreen";
import { ProposalsScreen } from "../features/proposals/ProposalsScreen";
import { QualityScreen } from "../features/quality/QualityScreen";
import { ScenariosScreen } from "../features/scenarios/ScenariosScreen";
import { OrdersScreen } from "../features/orders/OrdersScreen";
import { SuppliersScreen } from "../features/suppliers/SuppliersScreen";
import { NoticeProvider } from "../ui/NoticeProvider";
import { AppShell } from "./AppShell";
import { LoginScreen } from "./LoginScreen";
import { NoAccess } from "./NoAccess";
import { NotFound } from "./NotFound";
import { homePath } from "./routes";
import { SecondFactorResult } from "./SecondFactorResult";

/** The selected warehouse lives in the address (?almacen=), so a link reproduces the view (FR-002). */
const DashboardRoute: React.FC<{ userRoles: string[] }> = ({ userRoles }) => {
  const [params, setParams] = useSearchParams();
  const raw = params.get("almacen");
  const warehouse = raw !== null && /^\d+$/.test(raw) ? parseInt(raw, 10) : undefined;
  const select = useCallback(
    (id: number | undefined) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (id === undefined) next.delete("almacen");
          else next.set("almacen", String(id));
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );
  const rawProduct = params.get("producto");
  const product = rawProduct !== null && rawProduct.trim() !== "" && rawProduct.length <= 60 ? rawProduct : null;
  const selectProduct = useCallback(
    (sku: string | null) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (sku === null) next.delete("producto");
          else next.set("producto", sku);
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );
  return <DashboardScreen selectedWarehouse={warehouse} onSelectWarehouse={select} selectedProduct={product} onSelectProduct={selectProduct} userRoles={userRoles} />;
};

/** The proposals screen, filtered to one SKU when arriving from a product's detail (?sku=), with a way back to it (?volver=). */
const ProposalsRoute: React.FC<{ userRoles: string[] }> = ({ userRoles }) => {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const sku = params.get("sku") || undefined;
  const back = params.get("volver");
  const backAction = back !== null && back.trim() !== "" && back.length <= 60 ? (
    <Link className="mmi-button mmi-button--secondary mmi-button--small" to={`/panel?producto=${encodeURIComponent(back)}`}>
      {t("proposals.back_to_product")}
    </Link>
  ) : undefined;
  return <ProposalsScreen userRoles={userRoles} skuFilter={sku} onClearSku={() => setParams({}, { replace: true })} backAction={backAction} />;
};

const OrdersRoute: React.FC<{ userRoles: string[] }> = ({ userRoles }) => {
  const [params] = useSearchParams();
  return <OrdersScreen userRoles={userRoles} openId={params.get("pedido") ?? undefined} />;
};

export const App: React.FC = () => {
  const [session, setSession] = useState<UserSession | null>(null);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [checked, setChecked] = useState(false);
  const [features, setFeatures] = useState<string[]>([]);
  const sessionRef = useRef<UserSession | null>(null);
  sessionRef.current = session;

  useEffect(() => {
    api
      .getMe()
      .then(setSession)
      .catch(() => setSession(null))
      .finally(() => setChecked(true));
  }, []);

  useEffect(() => {
    // The local-only loader exists only in the local environment: ask once per session, and only people who may use it.
    const roles = session?.roles ?? [];
    if (!session || !(roles.includes("buyer") || roles.includes("admin"))) {
      setFeatures([]);
      return;
    }
    api
      .getLocalLoadCapability()
      .then((c) => setFeatures(c.enabled ? ["localLoad"] : []))
      .catch(() => setFeatures([]));
  }, [session]);

  useEffect(() => {
    // A 401 from one call is confirmed with the session probe before the session is declared expired.
    let probing = false;
    onUnauthorized(() => {
      if (probing || !sessionRef.current) return;
      probing = true;
      api
        .getMe()
        .then(setSession)
        .catch((err) => {
          if (err instanceof ApiError && err.status === 401) {
            setSessionExpired(true);
            setSession(null);
          }
        })
        .finally(() => {
          probing = false;
        });
    });
    return () => onUnauthorized(null);
  }, []);

  useEffect(() => {
    // A refusal for lack of a role may mean the roles changed while a screen was open: re-read them so the menu is current.
    let reading = false;
    onForbidden(() => {
      if (reading || !sessionRef.current) return;
      reading = true;
      api
        .getMe()
        .then((me) => setSession((prev) => (prev && JSON.stringify(prev.roles) === JSON.stringify(me.roles) ? prev : me)))
        .catch(() => undefined)
        .finally(() => {
          reading = false;
        });
    });
    return () => onForbidden(null);
  }, []);

  const handleDevLogin = async (role: string) => {
    const roles = role === "viewer" || role === "shop" ? [role] : ["viewer", role];
    const user = await api.devLogin(`${role}-1`, roles);
    setSessionExpired(false);
    setSession(user);
  };

  const handleLogout = async () => {
    await api.logout();
    setSession(null);
  };

  const userRoles = session?.roles || ["viewer"];

  if (!checked) return <div className="mmi-login" aria-busy="true" />;
  if (!session) return <LoginScreen sessionExpired={sessionExpired} onDevLogin={handleDevLogin} />;

  return (
    <NoticeProvider>
    <Routes>
      <Route path="segundo-factor" element={<SecondFactorResult />} />
      <Route element={<AppShell session={session} roles={userRoles} sessionExpired={sessionExpired} onLogout={handleLogout} features={features} />}>
        <Route index element={<Navigate to={homePath(userRoles)} replace />} />
        <Route path="panel" element={<DashboardRoute userRoles={userRoles} />} />
        <Route path="panel/skus/:sku" element={<SkuDetailPage />} />
        <Route path="calidad" element={<QualityScreen userRoles={userRoles} showLocalReview={features.includes("localLoad")} />} />
        <Route path="propuestas" element={<ProposalsRoute userRoles={userRoles} />} />
        <Route path="escenarios" element={<ScenariosScreen userRoles={userRoles} />} />
        <Route path="pedidos" element={<OrdersRoute userRoles={userRoles} />} />
        <Route path="costes" element={<CostsScreen userRoles={userRoles} userId={session?.user_id} />} />
        <Route path="proveedores" element={<SuppliersScreen userRoles={userRoles} />} />
        <Route path="importaciones" element={<ImportScreen userRoles={userRoles} />} />
        <Route path="carga-local" element={features.includes("localLoad") ? <LocalLoadScreen userRoles={userRoles} /> : <NotFound />} />
        <Route path="configuracion" element={<PoliciesScreen userRoles={userRoles} />} />
        <Route
          path="administracion"
          element={
            userRoles.includes("admin") ? (
              <>
                <AdminStatusScreen />
                <OpsCards />
                <QueuePanel />
                <AlertsPanel />
                <RolesScreen />
                <AuditScreen />
              </>
            ) : (
              <NoAccess />
            )
          }
        />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
    </NoticeProvider>
  );
};

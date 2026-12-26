import React from "react";
import { NoAccess } from "../../app/NoAccess";
import { RouteTabs } from "../../app/RouteTabs";
import { AdminStatusScreen } from "./AdminStatusScreen";
import { AlertsPanel } from "./AlertsPanel";
import { AuditScreen } from "./AuditScreen";
import { OpsCards } from "./OpsCards";
import { QueuePanel } from "./QueuePanel";
import { RolesScreen } from "./RolesScreen";

/** Administración, one tab per task. Only the open tab loads its data. */
export const AdminScreen: React.FC<{ userRoles: string[] }> = ({ userRoles }) => {
  if (!userRoles.includes("admin")) return <NoAccess />;
  return (
    <RouteTabs screen="administracion" userRoles={userRoles}>
      {(tab) => (
        <>
          {tab === "estado" && (
            <>
              <OpsCards />
              <AdminStatusScreen />
            </>
          )}
          {tab === "alertas" && (
            <>
              <AlertsPanel />
              <QueuePanel />
            </>
          )}
          {tab === "usuarios" && <RolesScreen />}
          {tab === "registro" && <AuditScreen />}
        </>
      )}
    </RouteTabs>
  );
};

import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { DataStatus } from "../api/generated/dto/data_status.v1.schema";
import { formatDateTime } from "../i18n/formatters";
import { Icon } from "../ui/Icon";

/** Says why figures are missing, partial or old (feature 023). Silent when the data is complete or the status cannot be read: the screens report their own errors. */
export const DataStatusBanner: React.FC<{ path: string; isAdmin: boolean }> = ({ path, isAdmin }) => {
  const { t } = useTranslation();
  const [status, setStatus] = useState<DataStatus | null>(null);

  useEffect(() => {
    let current = true;
    api.getDataStatus().then(
      (s) => current && setStatus(s),
      () => current && setStatus(null),
    );
    return () => {
      current = false;
    };
  }, [path]);

  if (!status || status.state === "complete") return null;
  const key = status.state === "failing" && !status.as_of ? "failing_empty" : status.state;
  return (
    <div className={status.state === "loading" ? "mmi-banner mmi-banner--info" : "mmi-banner"} role="status">
      <Icon name={status.state === "loading" ? "info" : "warning"} />
      <p>
        {t(`data_status.${key}`, { fecha: status.as_of ? formatDateTime(status.as_of) : "" })}{" "}
        {isAdmin && <Link to="/administracion">{t("data_status.link")}</Link>}
      </p>
    </div>
  );
};

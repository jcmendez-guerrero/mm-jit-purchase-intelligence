import React from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { PageHeader } from "../ui/PageHeader";
import { DEFAULT_PATH } from "./routes";

export const NotFound: React.FC = () => {
  const { t } = useTranslation();
  return (
    <>
      <PageHeader trail={[<Link key="panel" to={DEFAULT_PATH}>{t("nav.dashboard")}</Link>]} title={t("shell.not_found.title")} description={t("shell.not_found.hint")} />
      <Link className="mmi-button mmi-button--secondary" to={DEFAULT_PATH}>
        {t("shell.no_access.action")}
      </Link>
    </>
  );
};

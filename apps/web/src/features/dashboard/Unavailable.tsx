import React from "react";
import { useTranslation } from "react-i18next";
import { Button } from "../../ui/Button";

/** One block that could not be loaded, while the rest of the Panel stays. */
export const Unavailable: React.FC<{ onRetry: () => void }> = ({ onRetry }) => {
  const { t } = useTranslation();
  return (
    <>
      <p role="alert">{t("dashboard.card_unavailable")}</p>
      <Button variant="secondary" small onClick={onRetry}>
        {t("ui.error.retry")}
      </Button>
    </>
  );
};

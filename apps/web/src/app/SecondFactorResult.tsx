import React from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

/** Where the tab opened to verify the second factor again ends: the work goes on in the other tab. */
export const SecondFactorResult: React.FC = () => {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const result = params.has("error") ? "failed" : "ok";
  return (
    <main className="mmi-state" id="contenido">
      <h1 className="mmi-state__title">{t(`mfa.result.${result}`)}</h1>
      <p className="mmi-state__hint">{t(`mfa.result.${result}_hint`)}</p>
    </main>
  );
};

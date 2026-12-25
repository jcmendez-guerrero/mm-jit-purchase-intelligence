import React, { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, errorMessage } from "../api/client";
import { Button } from "./Button";

/** Why an action failed. A stale second factor also offers to verify again without leaving the page, so what was typed stays (feature 022, T100). */
export const ActionError: React.FC<{ error: unknown }> = ({ error }) => {
  const { t } = useTranslation();
  if (!error) return null;
  return (
    <>
      <p role="alert" className="mmi-error">
        {typeof error === "string"
          ? error
          : errorMessage(error, t("common.error"))}
      </p>
      {error instanceof ApiError && error.code === "auth_mfa_stale" && (
        <RenewSecondFactor />
      )}
    </>
  );
};

/** Entra signs in again in another tab and keeps this session's token, so this page goes on working. Locally the role chooser's sign-in is repeated. */
const RenewSecondFactor: React.FC = () => {
  const { t } = useTranslation();
  const [mode, setMode] = useState<string | null>(null);
  const [told, setTold] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    api.getAuthConfig().then(
      (c) => alive && setMode(c.mode),
      () => alive && setMode("entra"),
    );
    return () => {
      alive = false;
    };
  }, []);
  const again = async () => {
    try {
      const me = await api.getMe();
      await api.devLogin(me.user_id, me.roles);
      setTold(t("mfa.renew.done"));
    } catch (err) {
      setTold(errorMessage(err, t("common.error")));
    }
  };
  if (mode === "dev")
    return (
      <p role="status">
        {told ?? (
          <Button small variant="secondary" onClick={again}>
            {t("mfa.renew.action")}
          </Button>
        )}
      </p>
    );
  if (mode !== "entra") return null;
  return (
    <p>
      <a
        className="mmi-button mmi-button--secondary mmi-button--small"
        href="/api/auth/login?renew=1"
        target="_blank"
        rel="noopener"
      >
        {t("mfa.renew.action_tab")}
      </a>{" "}
      {t("mfa.renew.hint")}
    </p>
  );
};

import React, { useContext } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import { UNSAFE_DataRouterContext, useBlocker } from "react-router-dom";
import { ConfirmDialog } from "./ConfirmDialog";
import { useUnsavedChanges } from "./useUnsavedChanges";

const Guard: React.FC<{ dirty: boolean; param: string | undefined }> = ({ dirty, param }) => {
  const { t } = useTranslation();
  const named = (search: string) => (param ? new URLSearchParams(search).get(param) : null);
  // The rest of the query only holds how a table is viewed: changing it keeps the form.
  const blocker = useBlocker(({ currentLocation, nextLocation }) => dirty && (currentLocation.pathname !== nextLocation.pathname || named(currentLocation.search) !== named(nextLocation.search)));
  // On the page itself: the form may be inside something hidden at the moment, and the question must still be seen.
  return createPortal(
    <ConfirmDialog
      open={blocker.state === "blocked"}
      tone="danger"
      title={t("ui.unsaved.title")}
      effect={t("ui.unsaved.effect")}
      confirmLabel={t("ui.unsaved.leave")}
      cancelLabel={t("ui.unsaved.stay")}
      onConfirm={() => blocker.state === "blocked" && blocker.proceed()}
      onCancel={() => blocker.state === "blocked" && blocker.reset()}
    />,
    document.body,
  );
};

/**
 * Put this next to a form: it warns before the tab closes and asks before an in-app navigation discards edits.
 * `param` is the address parameter that names the thing being edited: opening another one discards the edits too.
 * In-app blocking needs the data router; without one (isolated component tests) only the tab-close warning applies.
 */
export const UnsavedChangesPrompt: React.FC<{ dirty: boolean; param?: string }> = ({ dirty, param }) => {
  useUnsavedChanges(dirty);
  const router = useContext(UNSAFE_DataRouterContext);
  // A router supports one blocker at a time, so only a form with edits to lose registers one.
  return router && dirty ? <Guard dirty={dirty} param={param} /> : null;
};

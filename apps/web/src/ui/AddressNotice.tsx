import React from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router-dom";

/** For a screen whose tables all have a prefix: names what the address carries and no part of the screen understands. `known` holds names, or prefixes that end in a dot; `unresolved` the known names whose value matches nothing. */
export const AddressNotice: React.FC<{ known: readonly string[]; unresolved?: readonly string[] }> = ({ known, unresolved = [] }) => {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const strange = [...params.keys()].filter((k) => !known.some((n) => (n.endsWith(".") ? k.startsWith(n) : k === n)));
  const names = [...new Set([...strange, ...unresolved])];
  return names.length === 0 ? null : <p role="note">{t("ui.table.ignored", { names: names.join(", ") })}</p>;
};

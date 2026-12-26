import i18n, { type FormatterModule } from "i18next";
import { initReactI18next } from "react-i18next";
import esES from "./es-ES.json";
import { formatPlain } from "./formatters";

/** A number put in a sentence is written the Spanish way without each screen asking for it. */
const numbers: FormatterModule = {
  type: "formatter",
  init: () => undefined,
  add: () => undefined,
  addCached: () => undefined,
  format: (value: unknown) => (typeof value === "number" ? formatPlain(value) : value) as string,
};

i18n.use(initReactI18next).use(numbers).init({
  resources: {
    "es-ES": {
      translation: esES,
    },
  },
  lng: "es-ES",
  fallbackLng: "es-ES",
  // A key missing at run time shows readable Spanish, never the raw key; development still sees which key it was.
  parseMissingKeyHandler: (key: string, defaultValue?: string) => {
    if (defaultValue) return defaultValue;
    if (import.meta.env.DEV) console.warn(`[i18n] missing key: ${key}`);
    return (esES as Record<string, string>)["common.text_unavailable"] ?? "";
  },
  interpolation: {
    escapeValue: false,
    alwaysFormat: true,
  },
});

export default i18n;

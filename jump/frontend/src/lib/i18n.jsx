import { createContext, useContext, useEffect, useMemo } from "react";
import { en } from "./i18n.en";

// Round 4 Patch A: the app is English-only. Arabic strings (i18n.ar.js) are
// kept in the repo for future re-introduction but are no longer imported or
// rendered. The `lang` value is locked to "en" and `setLang` is a no-op so
// existing components (Faq.jsx, Card.jsx, etc.) keep working without edits.

const I18nCtx = createContext(null);

export function I18nProvider({ children }) {
  useEffect(() => {
    document.documentElement.setAttribute("lang", "en");
    document.documentElement.setAttribute("dir", "ltr");
  }, []);

  const value = useMemo(
    () => ({
      lang: "en",
      setLang: () => {},
      t: (key, fallback) => en[key] ?? fallback ?? key,
    }),
    [],
  );
  return <I18nCtx.Provider value={value}>{children}</I18nCtx.Provider>;
}

export function useT() {
  return useContext(I18nCtx);
}

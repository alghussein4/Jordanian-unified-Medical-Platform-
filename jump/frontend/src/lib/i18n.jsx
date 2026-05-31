import { createContext, useContext, useEffect, useMemo } from "react";
import { en } from "./i18n.en";

const I18nCtx = createContext(null);

// English-only platform. The Arabic locale and language switching were removed;
// `lang` is fixed to "en" and `setLang` is a no-op kept for call-site compatibility.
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
    []
  );

  return <I18nCtx.Provider value={value}>{children}</I18nCtx.Provider>;
}

export function useT() {
  return useContext(I18nCtx);
}

import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { en } from "./i18n.en";
import { ar } from "./i18n.ar";

const STRINGS = { en, ar };

const I18nCtx = createContext(null);

export function I18nProvider({ children }) {
  const [lang, setLangState] = useState(
    () => localStorage.getItem("jump-lang") || "en"
  );

  function setLang(next) {
    localStorage.setItem("jump-lang", next);
    setLangState(next);
  }

  useEffect(() => {
    document.documentElement.setAttribute("lang", lang);
    // Always LTR — no RTL layout changes
    document.documentElement.setAttribute("dir", "ltr");
  }, [lang]);

  const value = useMemo(
    () => ({
      lang,
      setLang,
      t: (key, fallback) => STRINGS[lang]?.[key] ?? en[key] ?? fallback ?? key,
    }),
    [lang]
  );

  return <I18nCtx.Provider value={value}>{children}</I18nCtx.Provider>;
}

export function useT() {
  return useContext(I18nCtx);
}

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { en } from "./i18n.en";
import { ar } from "./i18n.ar";

const I18nCtx = createContext(null);
const KEY = "jump.lang";
const dictionaries = { en, ar };

export function I18nProvider({ children }) {
  const [lang, setLangState] = useState(() => localStorage.getItem(KEY) || "en");

  useEffect(() => {
    document.documentElement.setAttribute("lang", lang);
    // Brief: dir stays LTR even when lang=ar
    document.documentElement.setAttribute("dir", "ltr");
    localStorage.setItem(KEY, lang);
  }, [lang]);

  const setLang = useCallback((next) => setLangState(next), []);

  const t = useCallback(
    (key, fallback) => {
      const dict = dictionaries[lang] || en;
      return dict[key] ?? en[key] ?? fallback ?? key;
    },
    [lang],
  );

  const value = useMemo(() => ({ lang, setLang, t }), [lang, t, setLang]);
  return <I18nCtx.Provider value={value}>{children}</I18nCtx.Provider>;
}

export function useT() {
  return useContext(I18nCtx);
}

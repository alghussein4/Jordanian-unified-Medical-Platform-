import { Link, Outlet } from "react-router-dom";
import { Icon } from "../components/Icons";
import { useT } from "../lib/i18n";
import { useTheme } from "../lib/theme";

export function PublicLayout() {
  const { t, lang, setLang } = useT();
  const { theme, toggle } = useTheme();
  return (
    <div className="min-h-screen bg-bg text-text">
      <header className="border-b border-border bg-bg/70 backdrop-blur sticky top-0 z-30">
        <div className="max-w-6xl mx-auto px-5 py-3 flex items-center justify-between">
          <Link to="/" className="flex items-center gap-2">
            <span className="rounded-xl p-1.5 bg-[color-mix(in_oklch,var(--color-primary)_22%,var(--color-surface))] text-[var(--color-primary)] border border-[color-mix(in_oklch,var(--color-primary)_30%,transparent)]">
              <Icon.Heart />
            </span>
            <span className="display font-bold text-lg">JUMP</span>
            <span className="hidden md:inline text-xs text-muted">{t("tagline")}</span>
          </Link>
          <nav className="flex items-center gap-2">
            <Link className="hidden md:inline text-sm hover:text-[var(--color-primary)] mx-2" to="/faq">
              {t("portal_faq_title")}
            </Link>
            <Link className="hidden md:inline text-sm hover:text-[var(--color-primary)] mx-2" to="/login">
              {t("login_btn")}
            </Link>
            <button onClick={() => setLang(lang === "en" ? "ar" : "en")} className="rounded-xl border border-border px-2 py-1 mono text-xs hover:bg-elevated">{lang.toUpperCase()}</button>
            <button onClick={toggle} className="rounded-xl border border-border p-2 hover:bg-elevated">
              {theme === "dark" ? <Icon.Sun /> : <Icon.Moon />}
            </button>
          </nav>
        </div>
      </header>
      <main>
        <Outlet />
      </main>
      <footer className="mt-12 border-t border-border">
        <div className="max-w-6xl mx-auto px-5 py-6 text-xs text-muted flex flex-wrap items-center justify-between gap-3">
          <span>© 2026 Ministry of Health, Hashemite Kingdom of Jordan</span>
          <span>JUMP — A coordinated, dignified path to giving life.</span>
        </div>
      </footer>
    </div>
  );
}

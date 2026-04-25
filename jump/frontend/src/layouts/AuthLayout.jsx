import { Outlet, Link } from "react-router-dom";
import { Icon } from "../components/Icons";
import { useT } from "../lib/i18n";
import { useTheme } from "../lib/theme";

export function AuthLayout() {
  const { t, lang, setLang } = useT();
  const { theme, toggle } = useTheme();
  return (
    <div className="min-h-screen bg-bg text-text grid md:grid-cols-2">
      <div className="hidden md:flex flex-col justify-between p-10 bg-[color-mix(in_oklch,var(--color-primary)_8%,var(--color-bg))] border-r border-border">
        <Link to="/" className="flex items-center gap-3">
          <span className="rounded-xl p-2 bg-[color-mix(in_oklch,var(--color-primary)_22%,var(--color-surface))] text-[var(--color-primary)] border border-[color-mix(in_oklch,var(--color-primary)_30%,transparent)]">
            <Icon.Heart width={22} height={22} />
          </span>
          <div>
            <p className="display text-xl font-bold leading-none">JUMP</p>
            <p className="text-xs text-muted">{t("tagline")}</p>
          </div>
        </Link>
        <div className="space-y-4 max-w-md">
          <h2 className="display text-3xl font-semibold">{t("login_sub")}</h2>
          <p className="text-muted">
            From a paramedic's first scan to a recipient's final stitch, JUMP unites every step of organ care under one secure, ministry-grade platform.
          </p>
          <ul className="text-sm text-muted space-y-2">
            <li>• Live cold-ischemia monitoring across hospitals</li>
            <li>• AI-assisted donor suitability and viability</li>
            <li>• MoH-approved match release with full audit trail</li>
            <li>• Multilingual family consent (Sunni & Shia fatwa references)</li>
          </ul>
        </div>
        <p className="text-xs text-muted">© 2026 Ministry of Health — Hashemite Kingdom of Jordan</p>
      </div>
      <div className="flex flex-col">
        <div className="flex justify-end gap-2 p-4">
          <button onClick={() => setLang(lang === "en" ? "ar" : "en")} className="rounded-xl border border-border px-2 py-1 mono text-xs hover:bg-elevated">{lang.toUpperCase()}</button>
          <button onClick={toggle} className="rounded-xl border border-border p-2 hover:bg-elevated">
            {theme === "dark" ? <Icon.Sun /> : <Icon.Moon />}
          </button>
        </div>
        <div className="flex-1 flex items-center justify-center px-6">
          <Outlet />
        </div>
      </div>
    </div>
  );
}

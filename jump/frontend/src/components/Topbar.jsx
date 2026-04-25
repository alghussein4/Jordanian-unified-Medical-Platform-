import { Icon } from "./Icons";
import { useAuth } from "../lib/auth";
import { useTheme } from "../lib/theme";
import { useT } from "../lib/i18n";
import { Badge } from "./UI";

export function Topbar() {
  const { user } = useAuth();
  const { theme, toggle } = useTheme();
  const { lang, setLang } = useT();

  return (
    <header className="sticky top-0 z-30 border-b border-border bg-bg/70 backdrop-blur">
      <div className="flex items-center justify-between gap-4 px-5 py-3">
        <div className="md:hidden flex items-center gap-2">
          <span className="rounded-lg p-1.5 bg-[color-mix(in_oklch,var(--color-primary)_22%,var(--color-surface))] text-[var(--color-primary)]">
            <Icon.Heart />
          </span>
          <span className="display font-bold">JUMP</span>
        </div>
        <div className="hidden md:flex items-center gap-3">
          <Badge tone="info">{user?.role || "—"}</Badge>
          {user?.hospital?.name_en && (
            <span className="text-sm text-muted">{user.hospital.name_en}</span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setLang(lang === "en" ? "ar" : "en")}
            title="Toggle language"
            className="inline-flex items-center gap-2 rounded-xl border border-border px-3 py-1.5 text-sm hover:bg-elevated"
          >
            <Icon.Globe />
            <span className="mono">{lang.toUpperCase()}</span>
          </button>
          <button
            onClick={toggle}
            title="Toggle theme"
            className="inline-flex items-center justify-center rounded-xl border border-border p-2 hover:bg-elevated"
          >
            {theme === "dark" ? <Icon.Sun /> : <Icon.Moon />}
          </button>
        </div>
      </div>
    </header>
  );
}

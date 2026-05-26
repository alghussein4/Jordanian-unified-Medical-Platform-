import { Icon } from "./Icons";
import { useAuth } from "../lib/auth";
import { Badge } from "./UI";
import { NotificationsBell } from "./NotificationsBell";
import { useT } from "../lib/i18n";

export function Topbar() {
  const { user } = useAuth();
  const { lang, setLang } = useT();

  return (
    <header className="sticky top-0 z-30 border-b border-border bg-bg/70 backdrop-blur">
      <div className="flex items-center justify-between gap-4 px-5 py-3">
        <div className="md:hidden flex items-center gap-2">
          <Icon.Brand size={28} />
          <span className="display font-bold">JUMP</span>
        </div>
        <div className="hidden md:flex items-center gap-3">
          <Badge tone="info">{user?.role || "—"}</Badge>
          {user?.hospital?.name_en && (
            <span className="text-sm text-muted">{user.hospital.name_en}</span>
          )}
        </div>
        <div className="flex items-center gap-2">
          {/* Language toggle */}
          <button
            onClick={() => setLang(lang === "en" ? "ar" : "en")}
            title={lang === "en" ? "Switch to Arabic" : "Switch to English"}
            className="inline-flex items-center justify-center rounded-xl border border-border w-9 h-9 text-xs font-semibold text-muted hover:bg-elevated transition"
          >
            {lang === "en" ? "AR" : "EN"}
          </button>

          {user && <NotificationsBell />}
        </div>
      </div>
    </header>
  );
}

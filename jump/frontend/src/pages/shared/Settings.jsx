import { Card, PageHeader, Badge } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { useTheme } from "../../lib/theme";
import { useAuth } from "../../lib/auth";

export default function Settings() {
  const { t, lang, setLang } = useT();
  const { theme, setTheme } = useTheme();
  const { user } = useAuth();

  return (
    <div>
      <PageHeader title={t("nav_settings")} subtitle="Personalise your JUMP workspace." />

      <div className="grid md:grid-cols-2 gap-4">
        <Card>
          <h2 className="display text-lg font-semibold mb-3">Account</h2>
          <ul className="text-sm space-y-2">
            <li><span className="text-muted">Name:</span> {user?.full_name}</li>
            <li><span className="text-muted">Email:</span> <span className="mono">{user?.email}</span></li>
            <li><span className="text-muted">Role:</span> <Badge tone="info">{user?.role}</Badge></li>
            {user?.hospital?.name_en && (
              <li><span className="text-muted">Hospital:</span> {user.hospital.name_en}</li>
            )}
          </ul>
        </Card>

        <Card>
          <h2 className="display text-lg font-semibold mb-3">{t("settings_lang")}</h2>
          <div className="flex gap-2">
            <button onClick={() => setLang("en")} className={`flex-1 rounded-xl border px-4 py-3 text-sm ${lang === "en" ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]" : "border-border"}`}>{t("english")}</button>
            <button onClick={() => setLang("ar")} className={`flex-1 rounded-xl border px-4 py-3 text-sm ${lang === "ar" ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]" : "border-border"}`}>{t("arabic")}</button>
          </div>

          <h2 className="display text-lg font-semibold mt-6 mb-3">{t("settings_theme")}</h2>
          <div className="flex gap-2">
            <button onClick={() => setTheme("dark")} className={`flex-1 rounded-xl border px-4 py-3 text-sm flex items-center justify-center gap-2 ${theme === "dark" ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]" : "border-border"}`}>
              <Icon.Moon /> {t("settings_dark")}
            </button>
            <button onClick={() => setTheme("light")} className={`flex-1 rounded-xl border px-4 py-3 text-sm flex items-center justify-center gap-2 ${theme === "light" ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]" : "border-border"}`}>
              <Icon.Sun /> {t("settings_light")}
            </button>
          </div>
        </Card>
      </div>
    </div>
  );
}

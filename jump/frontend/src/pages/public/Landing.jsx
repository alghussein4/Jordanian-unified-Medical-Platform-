import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import axios from "axios";

import { useAuth } from "../../lib/auth";
import { useT } from "../../lib/i18n";
import { useTheme } from "../../lib/theme";
import { Icon } from "../../components/Icons";

const ROLES = [
  {
    role: "DOCTOR",
    titleKey: "landing_role_doctor",
    subKey: "landing_role_doctor_sub",
    email: "doctor@jump.jo",
    icon: Icon.Heart,
  },
  {
    role: "LAB_TECH",
    titleKey: "landing_role_lab",
    subKey: "landing_role_lab_sub",
    email: "lab@jump.jo",
    icon: Icon.Beaker,
  },
  {
    role: "MOH",
    titleKey: "landing_role_moh",
    subKey: "landing_role_moh_sub",
    email: "moh@jump.jo",
    icon: Icon.Globe,
  },
];

const DEMO_PASSWORD = "JumpDemo!2026";
const APP_VERSION = "v2.4.1 · 2026";

export default function Landing() {
  const { user, login } = useAuth();
  const { t, lang, setLang } = useT();
  const { theme, toggle } = useTheme();
  const nav = useNavigate();

  const [role, setRole] = useState("DOCTOR");
  const [email, setEmail] = useState(ROLES[0].email);
  const [password, setPassword] = useState(DEMO_PASSWORD);
  const [remember, setRemember] = useState(true);
  const [showPwd, setShowPwd] = useState(false);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);

  const [stats, setStats] = useState({
    hospitals_count: null,
    governorates_count: null,
    active_users_count: null,
  });

  useEffect(() => {
    axios
      .get("/api/v1/portal/stats")
      .then((r) =>
        setStats({
          hospitals_count: r.data.hospitals_count ?? null,
          governorates_count: r.data.governorates_count ?? null,
          active_users_count: r.data.active_users_count ?? null,
        }),
      )
      .catch(() => {});
  }, []);

  // If a session already exists, send the user where they belong.
  useEffect(() => {
    if (!user) return;
    if (user.role === "MOH") nav("/app/coordination", { replace: true });
    else nav("/app/dashboard", { replace: true });
  }, [user, nav]);

  function pickRole(r) {
    const item = ROLES.find((x) => x.role === r);
    setRole(r);
    setEmail(item.email);
    setErr("");
  }

  async function submit(e) {
    e.preventDefault();
    setErr("");
    setLoading(true);
    try {
      const u = await login(email.trim().toLowerCase(), password);
      if (u.role === "MOH") nav("/app/coordination");
      else nav("/app/dashboard");
    } catch (ex) {
      setErr(
        ex?.response?.data?.detail ||
          t("landing_invalid_credentials", "Invalid email or password."),
      );
    } finally {
      setLoading(false);
    }
  }

  function ssoSignIn() {
    pickRole("MOH");
    setPassword(DEMO_PASSWORD);
  }

  const fmtNumber = useMemo(() => {
    return (n) => {
      if (n === null || n === undefined) return "—";
      if (n >= 1000) return `${(n / 1000).toFixed(n % 1000 === 0 ? 0 : 1)}K+`;
      return n.toLocaleString();
    };
  }, []);

  return (
    <div className="min-h-screen w-full bg-bg text-text grid lg:grid-cols-2">
      {/* ── Left panel — brand + welcome ─────────────────────────── */}
      <section
        className="relative flex flex-col justify-between p-8 md:p-12 lg:p-16 overflow-hidden"
        style={{
          background:
            "radial-gradient(ellipse at top left, color-mix(in oklch, var(--color-primary) 22%, var(--color-bg)) 0%, var(--color-bg) 55%)",
        }}
      >
        {/* subtle grid texture */}
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 opacity-[0.07]"
          style={{
            backgroundImage:
              "linear-gradient(var(--color-text) 1px, transparent 1px), linear-gradient(90deg, var(--color-text) 1px, transparent 1px)",
            backgroundSize: "44px 44px",
          }}
        />

        <header className="relative flex items-center gap-3">
          <span className="rounded-2xl p-2.5 bg-[color-mix(in_oklch,var(--color-primary)_28%,var(--color-surface))] text-[var(--color-primary)] border border-[color-mix(in_oklch,var(--color-primary)_38%,transparent)]">
            <Icon.Heart width={28} height={28} />
          </span>
          <div>
            <p className="display text-2xl font-bold leading-none">
              {t("brand")}
            </p>
            <p className="text-xs text-muted mt-1">{t("tagline")}</p>
          </div>
        </header>

        <div className="relative max-w-xl">
          <h1 className="display text-4xl md:text-5xl lg:text-6xl font-bold leading-[1.05]">
            {t("landing_welcome_title")}{" "}
            <span className="text-[var(--color-primary)]">{t("brand")}</span>
          </h1>
          <p className="mt-5 text-base md:text-lg text-muted max-w-lg">
            {t("landing_welcome_sub")}
          </p>

          <div className="mt-10 grid grid-cols-3 gap-6 max-w-md">
            <Stat
              value={fmtNumber(stats.hospitals_count)}
              label={t("landing_stat_hospitals")}
            />
            <Stat
              value={fmtNumber(stats.governorates_count)}
              label={t("landing_stat_governorates")}
            />
            <Stat
              value={fmtNumber(stats.active_users_count)}
              label={t("landing_stat_active_users")}
            />
          </div>
        </div>

        <footer className="relative flex items-center justify-between text-xs text-muted">
          <span className="inline-flex items-center gap-2">
            <Icon.Check />{" "}
            {t("landing_footer_encryption", "Government-grade end-to-end encryption")}
          </span>
          <span className="mono">{APP_VERSION}</span>
        </footer>
      </section>

      {/* ── Right panel — sign-in form ───────────────────────────── */}
      <section className="relative flex flex-col bg-surface border-l border-border">
        <div className="flex items-center justify-end gap-2 p-4">
          <button
            onClick={() => setLang(lang === "en" ? "ar" : "en")}
            className="rounded-xl border border-border px-2.5 py-1.5 mono text-xs hover:bg-elevated"
            aria-label="toggle language"
          >
            {lang.toUpperCase()}
          </button>
          <button
            onClick={toggle}
            className="rounded-xl border border-border p-2 hover:bg-elevated"
            aria-label="toggle theme"
          >
            {theme === "dark" ? <Icon.Sun /> : <Icon.Moon />}
          </button>
        </div>

        <div className="flex-1 flex items-center justify-center px-6 pb-10">
          <form onSubmit={submit} className="w-full max-w-md">
            <h2 className="display text-2xl md:text-3xl font-bold flex items-center gap-2">
              <Icon.Check /> {t("landing_signin_title")}
            </h2>
            <p className="text-muted text-sm mt-1">{t("landing_signin_as")}</p>

            <div className="mt-5 grid grid-cols-3 gap-2">
              {ROLES.map((r) => (
                <RoleCard
                  key={r.role}
                  selected={role === r.role}
                  onClick={() => pickRole(r.role)}
                  icon={r.icon}
                  title={t(r.titleKey)}
                  sub={t(r.subKey)}
                />
              ))}
            </div>

            <div className="mt-5">
              <label className="text-[0.7rem] uppercase tracking-widest text-muted">
                {t("landing_work_email")}
              </label>
              <div className="relative mt-1">
                <Icon.Donor className="absolute left-3 top-3.5 text-muted" />
                <input
                  className="!pl-10"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  autoComplete="email"
                />
              </div>
            </div>

            <div className="mt-4">
              <label className="text-[0.7rem] uppercase tracking-widest text-muted">
                {t("login_password")}
              </label>
              <div className="relative mt-1">
                <Icon.Check className="absolute left-3 top-3.5 text-muted" />
                <input
                  className="!pl-10 !pr-12"
                  type={showPwd ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  autoComplete="current-password"
                />
                <button
                  type="button"
                  onClick={() => setShowPwd((v) => !v)}
                  className="absolute right-2 top-2 rounded-lg p-1.5 text-muted hover:bg-elevated"
                  aria-label="toggle password visibility"
                >
                  {showPwd ? <Icon.Moon /> : <Icon.Sun />}
                </button>
              </div>
            </div>

            <div className="mt-3 flex items-center justify-between text-sm">
              <label className="inline-flex items-center gap-2 cursor-pointer text-muted">
                <input
                  type="checkbox"
                  className="!w-4 !h-4 !p-0 !m-0 accent-[var(--color-primary)]"
                  checked={remember}
                  onChange={(e) => setRemember(e.target.checked)}
                />
                <span>{t("landing_remember_me")}</span>
              </label>
              <Link
                to="/faq"
                className="text-[var(--color-primary)] hover:underline"
              >
                {t("landing_forgot_password")}
              </Link>
            </div>

            {err && (
              <p className="mt-3 text-sm text-[var(--color-danger)]">{err}</p>
            )}

            <button
              type="submit"
              disabled={loading}
              className="mt-5 w-full inline-flex items-center justify-center gap-2 rounded-xl px-5 py-3 font-semibold transition disabled:opacity-50 bg-[var(--color-primary)] text-[var(--color-primary-fg)] hover:opacity-90"
            >
              <Icon.Check />
              {loading ? t("loading") : t("landing_signin_btn")}
            </button>

            <div className="my-5 flex items-center gap-3 text-xs text-muted">
              <span className="flex-1 border-t border-border" />
              <span>{t("landing_or")}</span>
              <span className="flex-1 border-t border-border" />
            </div>

            <button
              type="button"
              onClick={ssoSignIn}
              className="w-full inline-flex items-center justify-center gap-2 rounded-xl px-5 py-3 font-medium border border-border bg-elevated hover:border-[color-mix(in_oklch,var(--color-primary)_60%,var(--color-border))] transition"
            >
              <span className="rounded-md p-1 bg-[var(--color-primary)] text-[var(--color-primary-fg)]">
                <Icon.Heart width={14} height={14} />
              </span>
              {t("landing_moh_sso")}
            </button>
          </form>
        </div>

        <footer className="px-6 pb-6 text-center text-[0.7rem] text-muted">
          {t("landing_footer_copyright")}
        </footer>
      </section>
    </div>
  );
}

function Stat({ value, label }) {
  return (
    <div>
      <p className="display text-3xl md:text-4xl font-bold">{value}</p>
      <p className="mt-1 text-[0.65rem] uppercase tracking-widest text-muted">
        {label}
      </p>
    </div>
  );
}

function RoleCard({ selected, onClick, icon: IconCmp, title, sub }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`rounded-2xl border p-3 text-center transition flex flex-col items-center gap-1.5 ${
        selected
          ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_14%,var(--color-surface))]"
          : "border-border hover:bg-elevated"
      }`}
    >
      <span
        className={`rounded-xl p-2 border ${
          selected
            ? "bg-[var(--color-primary)] text-[var(--color-primary-fg)] border-transparent"
            : "bg-elevated text-muted border-border"
        }`}
      >
        <IconCmp />
      </span>
      <span className="text-sm font-semibold leading-tight">{title}</span>
      <span className="text-[0.65rem] text-muted leading-tight">{sub}</span>
    </button>
  );
}

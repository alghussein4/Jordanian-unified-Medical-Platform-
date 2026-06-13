import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";
import { useT } from "../../lib/i18n";
import { loginAr } from "../../lib/i18n.login.ar";
import { Icon } from "../../components/Icons";
import { HeroCarousel } from "../../components/HeroCarousel";

const APP_VERSION = "v2.4.1 · 2026";

export default function Landing() {
  const { user, login } = useAuth();
  const { t: baseT, lang: baseLang } = useT();
  const nav = useNavigate();

  // Login-page-only Arabic toggle. Off by default; flipping it swaps the
  // strings (via loginAr, with English fallback) and the layout direction
  // without touching the global i18n provider or any other page.
  const [ar, setAr] = useState(false);
  const lang = ar ? "ar" : baseLang;
  const t = (key, fallback) =>
    ar ? loginAr[key] ?? baseT(key, fallback) : baseT(key, fallback);

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(true);
  const [showPwd, setShowPwd] = useState(false);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);

  const [stats, setStats] = useState({
    hospitals_count: null,
    governorates_count: null,
    active_users_count: null,
  });

  const [faqs, setFaqs] = useState([]);
  const [faqLoading, setFaqLoading] = useState(true);

  useEffect(() => {
    api
      .get("/portal/stats")
      .then((r) =>
        setStats({
          hospitals_count: r.data.hospitals_count ?? null,
          governorates_count: r.data.governorates_count ?? null,
          active_users_count: r.data.active_users_count ?? null,
        }),
      )
      .catch(() => {});
    api
      .get("/portal/faq")
      .then((r) => setFaqs(Array.isArray(r.data) ? r.data : []))
      .catch(() => {})
      .finally(() => setFaqLoading(false));
  }, []);

  // Reveal-on-scroll for the lower sections (Issue 17). Respects
  // prefers-reduced-motion: reduced users get everything visible at once.
  useEffect(() => {
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const els = document.querySelectorAll(".reveal");
    if (reduce) {
      els.forEach((el) => el.classList.add("is-visible"));
      return undefined;
    }
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((e) => {
          if (e.isIntersecting) {
            e.target.classList.add("is-visible");
            io.unobserve(e.target);
          }
        });
      },
      { threshold: 0.12 },
    );
    els.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, []);

  // If a session already exists, send the user where they belong.
  useEffect(() => {
    if (!user) return;
    if (user.role === "MOH") nav("/app/coordination", { replace: true });
    else if (user.role === "PATIENT") nav("/app/patient/dashboard", { replace: true });
    else nav("/app/dashboard", { replace: true });
  }, [user, nav]);

  async function submit(e) {
    e.preventDefault();
    setErr("");
    setLoading(true);
    try {
      const u = await login(email.trim().toLowerCase(), password);
      if (u.role === "MOH") nav("/app/coordination");
      else if (u.role === "PATIENT") nav("/app/patient/dashboard");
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

  const fmtNumber = useMemo(
    () => (n) => {
      if (n === null || n === undefined) return "—";
      if (n >= 1000) return `${(n / 1000).toFixed(n % 1000 === 0 ? 0 : 1)}K+`;
      return n.toLocaleString();
    },
    [],
  );

  // Pick four FAQs across categories for the teaser.
  const teaserFaqs = useMemo(() => {
    const order = ["religious", "medical", "legal", "process"];
    const byCat = order
      .map((c) => faqs.find((q) => q.category === c))
      .filter(Boolean);
    if (byCat.length >= 4) return byCat.slice(0, 4);
    const seen = new Set(byCat.map((q) => q.id));
    for (const q of faqs) {
      if (byCat.length >= 4) break;
      if (!seen.has(q.id)) {
        byCat.push(q);
        seen.add(q.id);
      }
    }
    return byCat;
  }, [faqs]);

  return (
    <div className="min-h-screen w-full bg-bg text-text" dir={ar ? "rtl" : "ltr"} lang={ar ? "ar" : "en"}>
      {/* Login-page language toggle — small pill fixed in the top corner. */}
      <button
        type="button"
        onClick={() => setAr((v) => !v)}
        className="fixed top-4 right-4 z-50 inline-flex items-center gap-1.5 rounded-full border border-border bg-surface/90 backdrop-blur px-3 py-1.5 text-sm font-semibold shadow-sm hover:bg-elevated transition"
        aria-label={ar ? "Switch to English" : "التبديل إلى العربية"}
        title={ar ? "Switch to English" : "التبديل إلى العربية"}
      >
        <Icon.Globe />
        <span>{ar ? "EN" : "ع"}</span>
      </button>

      {/* ════════ Section 1 — Split-screen welcome + sign-in ════════ */}
      <section className="min-h-screen w-full grid lg:grid-cols-2">
        {/* Left — brand + welcome */}
        <div
          className="relative flex flex-col justify-between p-8 md:p-12 lg:p-16 overflow-hidden"
          style={{
            background:
              "radial-gradient(ellipse at top left, color-mix(in oklch, var(--color-primary) 22%, var(--color-bg)) 0%, var(--color-bg) 55%)",
          }}
        >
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
            <Icon.Brand size={48} />
            <div>
              <p className="display text-2xl font-bold leading-none">{t("brand")}</p>
              <p className="text-xs text-muted mt-1">{t("tagline")}</p>
            </div>
          </header>

          <div className="relative max-w-xl">
            <h1 className="anim-rise display text-4xl md:text-5xl lg:text-6xl font-bold leading-[1.05]">
              {t("landing_welcome_title")}{" "}
              <span className="text-[var(--color-primary)]">{t("brand")}</span>
            </h1>
            <p className="anim-rise mt-5 text-base md:text-lg text-muted max-w-lg" style={{ animationDelay: "100ms" }}>
              {t("landing_welcome_sub")}
            </p>

            <div className="anim-rise mt-10 grid grid-cols-3 gap-6 max-w-md" style={{ animationDelay: "200ms" }}>
              <Stat value={stats.hospitals_count} format={fmtNumber} label={t("landing_stat_hospitals")} />
              <Stat value={stats.governorates_count} format={fmtNumber} label={t("landing_stat_governorates")} />
              <Stat value={stats.active_users_count} format={fmtNumber} label={t("landing_stat_active_users")} />
            </div>

            <div className="mt-8">
              <HeroCarousel />
            </div>

            <div className="anim-rise mt-8 flex flex-wrap gap-3" style={{ animationDelay: "300ms" }}>
              <a
                href="#donor-apply"
                className="cta-pulse inline-flex items-center gap-2 rounded-xl px-5 py-2.5 font-semibold transition bg-[var(--color-primary)] text-[var(--color-primary-fg)] hover:opacity-90"
              >
                <Icon.Heart /> {t("landing_donor_cta")}
              </a>
              <a
                href="#faq-teaser"
                className="inline-flex items-center gap-2 rounded-xl px-5 py-2.5 font-medium border border-border bg-surface hover:bg-elevated transition"
              >
                {t("landing_faq_view_all")}
              </a>
            </div>
          </div>

          <footer className="relative flex items-center justify-between text-xs text-muted">
            <span className="inline-flex items-center gap-2">
              <Icon.Check />{" "}
              {t("landing_footer_encryption", "Government-grade end-to-end encryption")}
            </span>
            <span className="mono">{APP_VERSION}</span>
          </footer>
        </div>

        {/* Right — sign-in form */}
        <div className="relative flex flex-col bg-surface border-l border-border">
          <div className="flex-1 flex items-center justify-center px-6 pb-10">
            <form onSubmit={submit} className="w-full max-w-md">
              <h2 className="display text-2xl md:text-3xl font-bold flex items-center gap-2">
                <Icon.Check /> {t("landing_signin_title")}
              </h2>
              <p className="text-muted text-sm mt-1">
                {t("landing_signin_sub", "Sign in with your platform credentials.")}
              </p>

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
                <Link to="/faq" className="text-[var(--color-primary)] hover:underline">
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

              <p className="mt-4 text-center text-sm text-muted">
                {t("landing_no_account", "Don't have an account?")}{" "}
                <Link
                  to="/signup"
                  className="font-semibold text-[var(--color-primary)] hover:underline"
                >
                  {t("landing_create_account", "Create account")}
                </Link>
              </p>
            </form>
          </div>

          <footer className="px-6 pb-6 text-center text-[0.7rem] text-muted">
            {t("landing_footer_copyright")}
          </footer>
        </div>
      </section>

      {/* ════════ Section 2 — Apply to be a donor ════════ */}
      <section
        id="donor-apply"
        className="reveal relative border-t border-border px-6 md:px-12 lg:px-16 py-16 md:py-20"
        style={{
          scrollMarginTop: "5rem",
          background:
            "radial-gradient(ellipse at bottom right, color-mix(in oklch, var(--color-primary) 16%, var(--color-bg)) 0%, var(--color-bg) 55%)",
        }}
      >
        <div className="max-w-7xl mx-auto grid lg:grid-cols-12 gap-10 lg:gap-16 items-center">
          <div className="lg:col-span-7">
            <p className="text-xs uppercase tracking-[0.18em] text-[var(--color-primary)] font-semibold">
              {t("landing_donor_eyebrow")}
            </p>
            <h2 className="display text-3xl md:text-4xl lg:text-5xl font-bold mt-3 leading-[1.1]">
              {t("landing_donor_title")}
            </h2>
            <p className="mt-5 text-base md:text-lg text-muted max-w-2xl">
              {t("landing_donor_sub")}
            </p>

            <div className="mt-7 flex flex-wrap gap-3">
              <Link
                to="/register"
                className="inline-flex items-center gap-2 rounded-xl px-6 py-3 font-semibold transition bg-[var(--color-primary)] text-[var(--color-primary-fg)] hover:opacity-90 shadow-lg shadow-[color-mix(in_oklch,var(--color-primary)_35%,transparent)]"
              >
                <Icon.Heart /> {t("landing_donor_cta")}
              </Link>
              <Link
                to="/faq"
                className="inline-flex items-center gap-2 rounded-xl px-6 py-3 font-medium border border-border bg-surface hover:bg-elevated transition"
              >
                {t("landing_donor_lookup")}
              </Link>
            </div>

            <div className="mt-10 grid sm:grid-cols-3 gap-4">
              <Benefit
                icon={Icon.Check}
                title={t("landing_donor_benefit_1_t")}
                body={t("landing_donor_benefit_1_b")}
              />
              <Benefit
                icon={Icon.Globe}
                title={t("landing_donor_benefit_2_t")}
                body={t("landing_donor_benefit_2_b")}
              />
              <Benefit
                icon={Icon.Beaker}
                title={t("landing_donor_benefit_3_t")}
                body={t("landing_donor_benefit_3_b")}
              />
            </div>

            {/* FAQ banner */}
            <Link
              to="/faq"
              className="group mt-8 flex items-center justify-between gap-4 rounded-2xl border border-[color-mix(in_oklch,var(--color-primary)_35%,var(--color-border))] bg-[color-mix(in_oklch,var(--color-primary)_8%,var(--color-surface))] px-6 py-4 transition hover:border-[var(--color-primary)] hover:bg-[color-mix(in_oklch,var(--color-primary)_14%,var(--color-surface))] hover:shadow-lg hover:shadow-[color-mix(in_oklch,var(--color-primary)_18%,transparent)]"
            >
              <div className="flex items-center gap-4">
                <span className="shrink-0 inline-flex items-center justify-center rounded-xl w-10 h-10 bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)] border border-[color-mix(in_oklch,var(--color-primary)_30%,transparent)] text-lg font-bold">
                  ?
                </span>
                <div>
                  <p className="font-semibold text-sm leading-tight">
                    {t("landing_donor_faq_prompt", "Have questions about organ donation?")}
                  </p>
                  <p className="text-xs text-muted mt-0.5">
                    {t("landing_donor_faq_sub", "Religious rulings, medical facts, legal rights — all answered.")}
                  </p>
                </div>
              </div>
              <span className="shrink-0 inline-flex items-center gap-1 text-[var(--color-primary)] text-sm font-semibold transition-transform group-hover:translate-x-1">
                {t("landing_faq_view_all", "View FAQ")} <span aria-hidden>→</span>
              </span>
            </Link>
          </div>

          {/* Donor card preview */}
          <div className="lg:col-span-5">
            <DonorCardPreview
              name={t("landing_donor_card_preview_name")}
              organs={t("landing_donor_card_preview_organs")}
              t={t}
              lang={lang}
            />
          </div>
        </div>
      </section>

      {/* ════════ Section 3 — FAQ teaser ════════ */}
      <section
        id="faq-teaser"
        className="reveal border-t border-border bg-bg px-6 md:px-12 lg:px-16 py-16 md:py-20"
        style={{ scrollMarginTop: "5rem" }}
      >
        <div className="max-w-5xl mx-auto">
          <div className="text-center max-w-2xl mx-auto">
            <p className="text-xs uppercase tracking-[0.18em] text-[var(--color-primary)] font-semibold">
              {t("landing_faq_eyebrow")}
            </p>
            <h2 className="display text-3xl md:text-4xl font-bold mt-3">
              {t("landing_faq_title")}
            </h2>
            <p className="mt-3 text-muted">{t("landing_faq_sub")}</p>
          </div>

          <div className="mt-10 grid md:grid-cols-2 gap-4">
            {faqLoading && (
              <p className="md:col-span-2 text-sm text-muted text-center">
                {t("landing_faq_loading")}
              </p>
            )}
            {!faqLoading &&
              teaserFaqs.map((q) => (
                <FaqCard key={q.id} q={q} lang={lang} />
              ))}
          </div>

          <div className="mt-10 text-center">
            <Link
              to="/faq"
              className="inline-flex items-center gap-2 rounded-xl px-6 py-3 font-medium border border-border bg-surface hover:bg-elevated transition"
            >
              {t("landing_faq_view_all")} <span aria-hidden>→</span>
            </Link>
          </div>
        </div>
      </section>

      {/* ════════ Footer ════════ */}
      <footer className="border-t border-border px-6 py-8 text-center text-xs text-muted">
        {t("landing_footer_copyright")}
      </footer>
    </div>
  );
}

function useCountUp(target, duration = 1200) {
  const [val, setVal] = useState(0);
  useEffect(() => {
    if (typeof target !== "number") return undefined;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduce) {
      setVal(target);
      return undefined;
    }
    let raf;
    const start = performance.now();
    const tick = (now) => {
      const p = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      setVal(target * eased);
      if (p < 1) raf = requestAnimationFrame(tick);
      else setVal(target);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [target, duration]);
  return val;
}

function Stat({ value, label, format }) {
  const n = useCountUp(typeof value === "number" ? value : null);
  const display =
    value === null || value === undefined
      ? "—"
      : format
        ? format(Math.round(n))
        : Math.round(n).toLocaleString();
  return (
    <div>
      <p className="display text-3xl md:text-4xl font-bold">{display}</p>
      <p className="mt-1 text-[0.65rem] uppercase tracking-widest text-muted">
        {label}
      </p>
    </div>
  );
}

function Benefit({ icon: IconCmp, title, body }) {
  return (
    <div className="rounded-2xl border border-border bg-surface p-5">
      <span className="inline-flex rounded-xl p-2 bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]">
        <IconCmp />
      </span>
      <p className="mt-3 font-semibold">{title}</p>
      <p className="mt-1 text-sm text-muted">{body}</p>
    </div>
  );
}

function DonorCardPreview({ name, organs, t, lang: _lang }) {
  const labelCard = t ? t("donor_card_label") : "Organ donor card";
  const labelVerified = t ? t("donor_card_verified") : "VERIFIED";
  const labelHolder = t ? t("donor_card_holder") : "Holder";
  const labelOrgans = t ? t("donor_card_organs") : "Organs pledged";
  const labelCardId = t ? t("donor_card_id") : "CARD ID";
  const labelScan = t ? t("donor_card_scan") : "Scan at any hospital";
  return (
    <div
      className="relative rounded-3xl border border-border bg-surface p-6 md:p-7 shadow-2xl shadow-[color-mix(in_oklch,var(--color-primary)_18%,transparent)]"
      style={{
        background:
          "linear-gradient(135deg, color-mix(in oklch, var(--color-primary) 22%, var(--color-surface)) 0%, var(--color-surface) 60%, color-mix(in oklch, var(--color-success) 14%, var(--color-surface)) 100%)",
      }}
    >
      <div className="flex items-start justify-between">
        <div className="flex items-center gap-2">
          <Icon.Brand size={32} />
          <div>
            <p className="display font-bold text-lg leading-none">JUMP</p>
            <p className="text-[0.65rem] uppercase tracking-widest text-muted mt-1">
              {labelCard}
            </p>
          </div>
        </div>
        <span className="rounded-full px-2.5 py-1 text-[0.65rem] font-semibold bg-[color-mix(in_oklch,var(--color-success)_18%,var(--color-surface))] text-[var(--color-success)] border border-[color-mix(in_oklch,var(--color-success)_36%,transparent)]">
          {labelVerified}
        </span>
      </div>

      <div className="mt-6">
        <p className="text-[0.65rem] uppercase tracking-widest text-muted">
          {labelHolder}
        </p>
        <p className="display text-xl font-bold mt-1">{name}</p>
      </div>

      <div className="mt-4">
        <p className="text-[0.65rem] uppercase tracking-widest text-muted">
          {labelOrgans}
        </p>
        <p className="text-sm font-medium mt-1">{organs}</p>
      </div>

      <div className="mt-5 flex items-end gap-4">
        <div
          aria-hidden
          className="rounded-xl p-2 bg-[var(--color-text)] text-[var(--color-bg)]"
        >
          {/* faux QR using a 7×7 grid */}
          <div
            className="grid"
            style={{
              gridTemplateColumns: "repeat(7, 8px)",
              gridAutoRows: "8px",
              gap: "1px",
            }}
          >
            {Array.from({ length: 49 }).map((_, i) => {
              // deterministic pseudo-random pattern
              const on = ((i * 37 + 11) % 5) < 3 || [0, 6, 42, 48].includes(i);
              return (
                <span
                  key={i}
                  style={{
                    background: on ? "var(--color-bg)" : "transparent",
                  }}
                />
              );
            })}
          </div>
        </div>
        <div className="text-[0.65rem] text-muted leading-tight">
          <p className="mono">{labelCardId}</p>
          <p className="mono mt-0.5">JO-2026-•••••</p>
          <p className="mt-2">{labelScan}</p>
        </div>
      </div>
    </div>
  );
}

function FaqCard({ q, lang }) {
  const question = lang === "ar" && q.question_ar ? q.question_ar : q.question_en;
  const answer = lang === "ar" && q.answer_ar ? q.answer_ar : q.answer_en;
  return (
    <details className="group rounded-2xl border border-border bg-surface p-5 open:bg-elevated transition">
      <summary className="cursor-pointer list-none flex items-start justify-between gap-4">
        <span className="font-semibold leading-snug">{question}</span>
        <span
          aria-hidden
          className="mt-1 shrink-0 rounded-full border border-border w-6 h-6 inline-flex items-center justify-center text-muted group-open:rotate-45 transition"
        >
          +
        </span>
      </summary>
      <p className="mt-3 text-sm text-muted leading-relaxed">{answer}</p>
    </details>
  );
}

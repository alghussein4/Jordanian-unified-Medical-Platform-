import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useT } from "../../lib/i18n";
import { api } from "../../lib/api";
import { Icon } from "../../components/Icons";

const STEP_ICONS = {
  register: Icon.Donor,
  verify:   Icon.Check,
  family:   Icon.Heart,
  hospital: Icon.Brand,
  match:    Icon.Globe,
};

const ORGAN_COLORS = [
  "bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]",
  "bg-[color-mix(in_oklch,var(--color-success)_18%,var(--color-surface))] text-[var(--color-success)]",
  "bg-[color-mix(in_oklch,var(--color-danger)_14%,var(--color-surface))] text-[var(--color-danger)]",
  "bg-[color-mix(in_oklch,#8b5cf6_18%,var(--color-surface))] text-[#8b5cf6]",
  "bg-elevated text-muted",
  "bg-[color-mix(in_oklch,#06b6d4_18%,var(--color-surface))] text-[#06b6d4]",
];

function StatCard({ value, label }) {
  return (
    <div className="rounded-2xl border border-border bg-surface p-5 text-center">
      <p className="display text-3xl font-bold">{value}</p>
      <p className="mt-1 text-xs uppercase tracking-widest text-muted">{label}</p>
    </div>
  );
}

function StepCard({ step, icon: _StepIcon = Icon.Check, titleEn, bodyEn, isLast }) {
  return (
    <div className="relative flex gap-5">
      <div className="flex flex-col items-center">
        <div className="w-10 h-10 rounded-full border-2 border-[var(--color-primary)]
          bg-[color-mix(in_oklch,var(--color-primary)_16%,var(--color-surface))]
          text-[var(--color-primary)] flex items-center justify-center shrink-0 font-bold text-sm">
          {step}
        </div>
        {!isLast && <div className="w-0.5 flex-1 mt-2 bg-border" />}
      </div>
      <div className={`pb-8 ${isLast ? "" : ""}`}>
        <h3 className="font-semibold text-base">{titleEn}</h3>
        <p className="mt-1 text-sm text-muted leading-relaxed">{bodyEn}</p>
      </div>
    </div>
  );
}

export default function Awareness() {
  const { lang } = useT();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get("/portal/awareness")
      .then(r => setData(r.data))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  if (loading) return (
    <div className="min-h-screen flex items-center justify-center text-muted text-sm">
      Loading awareness portal…
    </div>
  );

  if (!data) return (
    <div className="min-h-screen flex items-center justify-center text-muted text-sm">
      Could not load content. Please try again.
    </div>
  );

  const ar = lang === "ar";

  return (
    <div className="min-h-screen bg-bg text-text">
      {/* Hero */}
      <section
        className="relative px-6 md:px-16 py-20 md:py-28 text-center overflow-hidden"
        style={{
          background: "radial-gradient(ellipse at top, color-mix(in oklch, var(--color-primary) 20%, var(--color-bg)) 0%, var(--color-bg) 60%)",
        }}
      >
        <div aria-hidden className="pointer-events-none absolute inset-0 opacity-[0.06]"
          style={{
            backgroundImage: "linear-gradient(var(--color-text) 1px, transparent 1px), linear-gradient(90deg, var(--color-text) 1px, transparent 1px)",
            backgroundSize: "44px 44px",
          }}
        />
        <div className="relative max-w-3xl mx-auto">
          <div className="inline-flex items-center gap-2 rounded-full px-4 py-1.5 text-xs font-semibold
            bg-[color-mix(in_oklch,var(--color-primary)_16%,var(--color-surface))]
            text-[var(--color-primary)] border border-[color-mix(in_oklch,var(--color-primary)_30%,transparent)] mb-6">
            <Icon.Heart /> Organ Donation Awareness Portal
          </div>
          <h1 className="display text-4xl md:text-6xl font-bold leading-[1.05]">
            {ar ? data.hero.title_ar : data.hero.title_en}
          </h1>
          <p className="mt-5 text-base md:text-lg text-muted max-w-2xl mx-auto">
            {ar ? data.hero.subtitle_ar : data.hero.subtitle_en}
          </p>
          <div className="mt-8 flex flex-wrap gap-3 justify-center">
            <Link to="/register"
              className="inline-flex items-center gap-2 rounded-xl px-6 py-3 font-semibold
                bg-[var(--color-primary)] text-[var(--color-primary-fg)] hover:opacity-90 transition">
              <Icon.Heart /> Register as Donor
            </Link>
            <Link to="/faq"
              className="inline-flex items-center gap-2 rounded-xl px-6 py-3 font-medium
                border border-border bg-surface hover:bg-elevated transition">
              <Icon.Globe /> Read FAQs
            </Link>
          </div>
        </div>
      </section>

      {/* Stats */}
      <section className="border-t border-border px-6 md:px-16 py-12 bg-surface">
        <div className="max-w-5xl mx-auto">
          <h2 className="text-center text-xs uppercase tracking-widest text-muted mb-6">
            Jordan Organ Donation By The Numbers
          </h2>
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
            <StatCard value={data.statistics.patients_on_waitlist.toLocaleString()} label="On Waitlist" />
            <StatCard value={data.statistics.average_wait_years + " yrs"} label="Avg Wait" />
            <StatCard value={"~" + data.statistics.lives_saved_per_donor + "*"} label="Lives / Donor" />
            <StatCard value={data.statistics.registered_donors_jordan.toLocaleString()} label="Registered Donors" />
            <StatCard value={data.statistics.transplants_performed} label="Transplants" />
            <StatCard value={data.statistics.hospitals_authorized} label="Auth. Hospitals" />
          </div>
          <p className="mt-4 text-center text-[0.7rem] text-muted">
            {"* "}
            {ar
              ? "تقدير دولي للأرواح التي يمكن إنقاذها لكل متبرع وليس رقما من منصة JUMP — المصدر: "
              : "External estimate of lives that can be saved per donor, not a JUMP platform figure — source: "}
            {ar
              ? data.statistics.lives_saved_per_donor_source_ar
              : data.statistics.lives_saved_per_donor_source_en}
          </p>
        </div>
      </section>

      {/* Organs */}
      <section className="border-t border-border px-6 md:px-16 py-12">
        <div className="max-w-4xl mx-auto">
          <p className="text-xs uppercase tracking-widest text-[var(--color-primary)] font-semibold">
            Donatable Organs
          </p>
          <h2 className="display text-2xl md:text-3xl font-bold mt-2">
            What Can Be Donated?
          </h2>
          <div className="mt-6 grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-3">
            {data.organs.map((organ, i) => (
              <div key={organ.key}
                className={`rounded-2xl border border-border p-4 text-center ${ORGAN_COLORS[i % ORGAN_COLORS.length]}`}>
                <p className="font-bold text-base">{ar ? organ.ar : organ.en}</p>
                <p className="text-[0.65rem] mt-1 opacity-70">{organ.waitlist_pct}% of waitlist</p>
                {organ.can_live_donor && (
                  <span className="mt-2 inline-block rounded-full px-1.5 py-0.5 text-[0.55rem] font-semibold
                    bg-[color-mix(in_oklch,var(--color-success)_20%,transparent)]
                    text-[var(--color-success)] border border-[color-mix(in_oklch,var(--color-success)_30%,transparent)]">
                    Living donor possible
                  </span>
                )}
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Donation Process */}
      <section className="border-t border-border px-6 md:px-16 py-12 bg-surface">
        <div className="max-w-2xl mx-auto">
          <p className="text-xs uppercase tracking-widest text-[var(--color-primary)] font-semibold">
            How It Works
          </p>
          <h2 className="display text-2xl md:text-3xl font-bold mt-2 mb-8">
            The Donation Process
          </h2>
          <div>
            {data.process_steps.map((s, i) => {
              const StepIcon = STEP_ICONS[s.icon] ?? Icon.Check;
              return (
                <StepCard
                  key={s.step}
                  step={s.step}
                  icon={StepIcon}
                  titleEn={ar ? s.title_ar : s.title_en}
                  bodyEn={ar ? s.body_ar : s.body_en}
                  isLast={i === data.process_steps.length - 1}
                />
              );
            })}
          </div>
        </div>
      </section>

      {/* Educational Sections */}
      <section className="border-t border-border px-6 md:px-16 py-12">
        <div className="max-w-4xl mx-auto">
          <p className="text-xs uppercase tracking-widest text-[var(--color-primary)] font-semibold">
            Learn More
          </p>
          <h2 className="display text-2xl md:text-3xl font-bold mt-2 mb-8">
            Educational Information
          </h2>
          <div className="space-y-4">
            {data.educational_sections.map(sec => (
              <details key={sec.key}
                className="group rounded-2xl border border-border bg-surface p-6 open:bg-elevated transition">
                <summary className="cursor-pointer list-none flex items-center justify-between gap-4">
                  <span className="font-semibold text-base">
                    {ar ? sec.title_ar : sec.title_en}
                  </span>
                  <span aria-hidden
                    className="shrink-0 rounded-full border border-border w-7 h-7 inline-flex items-center justify-center text-muted group-open:rotate-45 transition text-lg leading-none">
                    +
                  </span>
                </summary>

                {sec.body_en && (
                  <p className="mt-4 text-sm text-muted leading-relaxed">
                    {ar ? sec.body_ar : sec.body_en}
                  </p>
                )}

                {sec.items && (
                  <div className="mt-4 space-y-3">
                    {sec.items.map((item, i) => (
                      <div key={i} className="rounded-xl border border-border bg-bg p-4">
                        <p className="text-sm font-medium text-[var(--color-danger)]">
                          Myth: {ar ? item.myth_ar : item.myth_en}
                        </p>
                        <p className="mt-1 text-sm text-[var(--color-success)]">
                          Fact: {ar ? item.fact_ar : item.fact_en}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </details>
            ))}
          </div>
        </div>
      </section>

      {/* CTA Footer */}
      <section
        className="border-t border-border px-6 md:px-16 py-16 text-center"
        style={{
          background: "radial-gradient(ellipse at bottom, color-mix(in oklch, var(--color-primary) 16%, var(--color-bg)) 0%, var(--color-bg) 60%)",
        }}
      >
        <Icon.Heart className="mx-auto text-[var(--color-primary)]" size={40} />
        <h2 className="display text-3xl font-bold mt-4">Ready to Make a Difference?</h2>
        <p className="mt-3 text-muted max-w-lg mx-auto">
          Your registration takes 2 minutes and could save up to 8 lives.
        </p>
        <Link to="/register"
          className="mt-6 inline-flex items-center gap-2 rounded-xl px-8 py-3 font-semibold
            bg-[var(--color-primary)] text-[var(--color-primary-fg)] hover:opacity-90 transition">
          <Icon.Heart /> Register Now — It&apos;s Free
        </Link>
      </section>

      <footer className="border-t border-border px-6 py-6 text-center text-xs text-muted">
        JUMP — Jordanian Unified Medical Platform · Ministry of Health
      </footer>
    </div>
  );
}

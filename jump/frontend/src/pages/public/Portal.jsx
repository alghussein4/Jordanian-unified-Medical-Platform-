import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import axios from "axios";
import { useT } from "../../lib/i18n";
import { Card, StatCard, Button } from "../../components/UI";
import { Icon } from "../../components/Icons";

export default function Portal() {
  const { t } = useT();
  const [stats, setStats] = useState(null);

  useEffect(() => {
    axios.get("/api/v1/portal/stats").then((r) => setStats(r.data)).catch(() => {});
  }, []);

  return (
    <div>
      <section className="px-5">
        <div className="max-w-6xl mx-auto py-16 md:py-24 grid md:grid-cols-2 gap-10 items-center">
          <div>
            <p className="inline-flex items-center gap-2 text-xs uppercase tracking-widest text-[var(--color-primary)] font-semibold mb-4">
              <Icon.Heart /> {t("tagline")}
            </p>
            <h1 className="display text-4xl md:text-6xl font-bold leading-[1.05]">
              {t("portal_hero_title")}
            </h1>
            <p className="mt-5 text-lg text-muted max-w-lg">{t("portal_hero_sub")}</p>
            <div className="mt-7 flex flex-wrap gap-3">
              <Button to="/register" size="lg">
                <Icon.Plus /> {t("portal_register")}
              </Button>
              <Button to="/faq" variant="secondary" size="lg">
                {t("portal_faq_title")}
              </Button>
            </div>
            <p className="mt-6 text-xs text-muted">
              Already have a card? <Link to="/card/demo" className="underline hover:text-[var(--color-primary)]">{t("portal_card_lookup")}</Link>
            </p>
          </div>
          <div className="relative">
            <div className="rounded-3xl border border-border bg-surface p-7 shadow-glow">
              <div className="flex items-center justify-between">
                <span className="text-xs uppercase tracking-widest text-muted">Donor card</span>
                <span className="text-xs text-[var(--color-primary)] mono">JUMP/JO</span>
              </div>
              <p className="mt-6 display text-3xl font-bold">Yousef Al-Khatib</p>
              <p className="text-muted text-sm mt-1">National ID • 9871234567</p>
              <div className="mt-6 flex flex-wrap gap-2">
                {["heart","liver","kidney","lungs","cornea"].map((o) => (
                  <span key={o} className="rounded-full border border-[color-mix(in_oklch,var(--color-primary)_30%,transparent)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)] px-3 py-1 text-xs uppercase tracking-wider">{o}</span>
                ))}
              </div>
              <div className="mt-7 grid grid-cols-3 gap-3 text-center">
                <Mini label="Pledged since" value="2024" />
                <Mini label="Family informed" value="Yes" />
                <Mini label="Up to" value="8 lives" />
              </div>
            </div>
            <div className="absolute -inset-2 -z-10 rounded-3xl bg-[radial-gradient(ellipse_at_top_right,color-mix(in_oklch,var(--color-primary)_30%,transparent),transparent_60%)]" />
          </div>
        </div>
      </section>

      <section className="px-5">
        <div className="max-w-6xl mx-auto pb-12 grid grid-cols-1 md:grid-cols-3 gap-4">
          <StatCard
            icon={Icon.Clock}
            label={t("portal_stat_waiting")}
            value={stats ? stats.waiting_list_count.toLocaleString() : "—"}
            sub="Across all governorates"
            tone="warning"
          />
          <StatCard
            icon={Icon.Alert}
            label={t("portal_stat_deaths")}
            value={stats ? stats.deaths_last_month.toLocaleString() : "—"}
            sub="Patients who died waiting"
            tone="critical"
          />
          <StatCard
            icon={Icon.Donor}
            label={t("portal_stat_donors")}
            value={stats ? stats.total_registered_donors.toLocaleString() : "—"}
            sub={`Each donor saves up to ${stats?.lives_saved_per_donor ?? 8} lives`}
            tone="success"
          />
        </div>
      </section>

      <section className="px-5 pb-16">
        <div className="max-w-6xl mx-auto grid md:grid-cols-3 gap-4">
          <FeatureCard icon={Icon.Doc} title="Three minutes to register" body="National ID, organs you wish to pledge, family notification, signature. Done." />
          <FeatureCard icon={Icon.Heart} title="Up to eight lives saved" body="Heart, two lungs, two kidneys, liver, pancreas, corneas." />
          <FeatureCard icon={Icon.Brain} title="Religious clarity" body="Permitted by both the Jordanian Iftaa Department and Sayyid al-Sistani." />
        </div>
      </section>
    </div>
  );
}

function Mini({ label, value }) {
  return (
    <div className="rounded-xl border border-border p-3">
      <p className="text-[0.6rem] uppercase tracking-widest text-muted">{label}</p>
      <p className="mt-1 text-sm font-semibold">{value}</p>
    </div>
  );
}

function FeatureCard({ icon: IconCmp, title, body }) {
  return (
    <Card>
      <span className="rounded-xl p-2 bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)] inline-flex border border-[color-mix(in_oklch,var(--color-primary)_28%,transparent)]">
        <IconCmp />
      </span>
      <p className="mt-4 display text-lg font-semibold">{title}</p>
      <p className="mt-2 text-sm text-muted">{body}</p>
    </Card>
  );
}

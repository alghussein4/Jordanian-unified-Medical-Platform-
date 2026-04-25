import { useState } from "react";
import { useNavigate } from "react-router-dom";
import axios from "axios";
import { useT } from "../../lib/i18n";
import { Button, Card, Badge } from "../../components/UI";
import { Icon } from "../../components/Icons";

const ORGAN_LIST = ["heart","liver","kidney","lungs","pancreas","cornea"];

export default function Register() {
  const { t } = useT();
  const nav = useNavigate();
  const [step, setStep] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [form, setForm] = useState({
    national_id: "", full_name: "", email: "", dob: "",
    organs_pledged: ["heart","liver","kidney","lungs","pancreas","cornea"],
    family_email: "", family_notified: true,
    consent: false,
  });

  const labels = [t("portal_step1"), t("portal_step2"), t("portal_step3"), t("portal_step4")];

  const next = () => setStep((s) => Math.min(3, s + 1));
  const back = () => setStep((s) => Math.max(0, s - 1));

  const submit = async () => {
    setSubmitting(true);
    try {
      const { data } = await axios.post("/api/v1/portal/register", form);
      nav(`/card/${data.qr_token}`);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="max-w-3xl mx-auto px-5 py-10 md:py-14">
      <h1 className="display text-3xl font-bold">{t("portal_register")}</h1>
      <p className="text-muted mt-2">{t("portal_hero_sub")}</p>

      <ol className="my-7 grid grid-cols-4 gap-2">
        {labels.map((label, i) => (
          <li key={i} className={`rounded-xl border px-3 py-2 ${i <= step ? "border-[color-mix(in_oklch,var(--color-primary)_45%,transparent)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]" : "border-border bg-surface text-muted"}`}>
            <p className="text-[0.6rem] uppercase tracking-widest">Step {i + 1}</p>
            <p className="text-sm font-semibold">{label}</p>
          </li>
        ))}
      </ol>

      <Card>
        {step === 0 && (
          <div className="grid md:grid-cols-2 gap-4">
            <div>
              <label>National ID</label>
              <input value={form.national_id} onChange={(e)=>setForm({...form, national_id: e.target.value})} placeholder="9871234567" />
            </div>
            <div>
              <label>Full name</label>
              <input value={form.full_name} onChange={(e)=>setForm({...form, full_name: e.target.value})} placeholder="Yousef Al-Khatib" />
            </div>
            <div>
              <label>Email</label>
              <input type="email" value={form.email} onChange={(e)=>setForm({...form, email: e.target.value})} placeholder="you@example.jo" />
            </div>
            <div>
              <label>Date of birth</label>
              <input type="date" value={form.dob} onChange={(e)=>setForm({...form, dob: e.target.value})} />
            </div>
          </div>
        )}

        {step === 1 && (
          <div>
            <p className="text-sm text-muted mb-3">Tap to toggle each organ. You can change these any time.</p>
            <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
              {ORGAN_LIST.map((organ) => {
                const on = form.organs_pledged.includes(organ);
                return (
                  <button
                    key={organ}
                    type="button"
                    onClick={() => setForm({
                      ...form,
                      organs_pledged: on
                        ? form.organs_pledged.filter((o)=>o !== organ)
                        : [...form.organs_pledged, organ],
                    })}
                    className={`rounded-xl border px-4 py-4 text-left transition ${on ? "border-[color-mix(in_oklch,var(--color-primary)_50%,transparent)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))]" : "border-border bg-surface hover:border-[color-mix(in_oklch,var(--color-primary)_35%,transparent)]"}`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="display font-semibold capitalize">{organ}</span>
                      {on ? <Badge tone="success">Pledged</Badge> : <Badge tone="muted">Off</Badge>}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="grid md:grid-cols-2 gap-4">
            <div>
              <label>Family contact email</label>
              <input type="email" value={form.family_email} onChange={(e)=>setForm({...form, family_email: e.target.value})} placeholder="family@example.jo" />
              <p className="mt-2 text-xs text-muted">Jordanian law requires family consent at the moment of donation. Notify them now to spare them an impossible decision later.</p>
            </div>
            <div>
              <label>Notify my family on registration</label>
              <div className="flex gap-2 pt-1">
                <button type="button" onClick={()=>setForm({...form, family_notified: true})} className={`flex-1 rounded-xl border px-3 py-2 text-sm ${form.family_notified ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))]" : "border-border"}`}>{t("yes")}</button>
                <button type="button" onClick={()=>setForm({...form, family_notified: false})} className={`flex-1 rounded-xl border px-3 py-2 text-sm ${!form.family_notified ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))]" : "border-border"}`}>{t("no")}</button>
              </div>
            </div>
          </div>
        )}

        {step === 3 && (
          <div>
            <p className="text-sm text-muted">Please review your pledge and digitally sign.</p>
            <div className="mt-3 rounded-xl border border-border p-4 bg-bg">
              <p className="text-sm"><span className="text-muted">Name:</span> {form.full_name || "—"}</p>
              <p className="text-sm"><span className="text-muted">National ID:</span> {form.national_id || "—"}</p>
              <p className="text-sm"><span className="text-muted">Date of birth:</span> {form.dob || "—"}</p>
              <p className="text-sm mt-2"><span className="text-muted">Organs pledged:</span> {form.organs_pledged.join(", ")}</p>
              <p className="text-sm"><span className="text-muted">Family notification:</span> {form.family_notified ? form.family_email || "yes" : "later"}</p>
            </div>
            <label className="!normal-case !tracking-normal !text-sm flex items-start gap-3 mt-4">
              <input type="checkbox" className="!w-4 !h-4 mt-0.5" checked={form.consent} onChange={(e)=>setForm({...form, consent: e.target.checked})} />
              <span className="text-text">I confirm this is my voluntary pledge under the laws of the Hashemite Kingdom of Jordan, and I authorise the Ministry of Health to act on it should I become a donor.</span>
            </label>
          </div>
        )}

        <div className="mt-6 flex items-center justify-between">
          <Button variant="ghost" onClick={back} disabled={step === 0}>
            {t("back")}
          </Button>
          {step < 3 ? (
            <Button onClick={next}>
              {t("next")} <Icon.ArrowRight />
            </Button>
          ) : (
            <Button onClick={submit} disabled={!form.consent || submitting}>
              {submitting ? t("loading") : <>{t("finish")} <Icon.Check /></>}
            </Button>
          )}
        </div>
      </Card>
    </div>
  );
}

import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../lib/api";
import { Card, Button, PageHeader, Badge } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { redactNationalId } from "../../lib/format";

const ORGANS = ["kidney", "liver"];
const LIVING_ORGANS = ["kidney", "liver"];
const BLOOD_TYPES = ["O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-"];

export default function NewDonor() {
  const { t } = useT();
  const [pathway, setPathway] = useState(null); // null | "deceased" | "living"

  if (!pathway) {
    return (
      <div>
        <PageHeader
          title={t("donor_register")}
          subtitle={t("donor_pathway_sub")}
        />
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <button
            onClick={() => setPathway("deceased")}
            className="text-left rounded-2xl border border-border bg-surface p-6 hover:border-[var(--color-primary)] transition"
          >
            <div className="flex items-center gap-3 mb-2">
              <span className="rounded-xl p-2 bg-[color-mix(in_oklch,var(--color-warning)_18%,var(--color-surface))] text-[var(--color-warning)] border border-[color-mix(in_oklch,var(--color-warning)_28%,transparent)]">
                <Icon.Brain />
              </span>
              <h3 className="display text-xl font-semibold">{t("donor_pathway_deceased")}</h3>
            </div>
            <p className="text-sm text-muted">{t("donor_pathway_deceased_sub")}</p>
          </button>
          <button
            onClick={() => setPathway("living")}
            className="text-left rounded-2xl border border-border bg-surface p-6 hover:border-[var(--color-primary)] transition"
          >
            <div className="flex items-center gap-3 mb-2">
              <span className="rounded-xl p-2 bg-[color-mix(in_oklch,var(--color-success)_18%,var(--color-surface))] text-[var(--color-success)] border border-[color-mix(in_oklch,var(--color-success)_28%,transparent)]">
                <Icon.Donor />
              </span>
              <h3 className="display text-xl font-semibold">{t("donor_pathway_living")}</h3>
            </div>
            <p className="text-sm text-muted">{t("donor_pathway_living_sub")}</p>
          </button>
        </div>
      </div>
    );
  }

  return pathway === "living"
    ? <LivingDonorWizard onBack={() => setPathway(null)} />
    : <DeceasedDonorWizard onBack={() => setPathway(null)} />;
}

/* ---------------- Deceased donor wizard (existing 5-step flow) ---------------- */

function DeceasedDonorWizard({ onBack }) {
  const { t } = useT();
  const nav = useNavigate();
  const [step, setStep] = useState(0);
  const [hospitals, setHospitals] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [form, setForm] = useState({
    kind: "deceased_brain",
    full_name: "",
    national_id: "",
    dob: "",
    sex: "",
    blood_type: "",
    nationality: "Jordanian",
    cause_of_death: "Cerebrovascular accident — brainstem haemorrhage",
    organs_pledged: ["kidney", "liver"],
    family_contact_name: "",
    family_contact_phone: "",
    notes: "",
    consent: false,
    registering_hospital: "",
  });

  useEffect(() => {
    api.get("/hospitals").then((r) => {
      setHospitals(r.data);
      if (r.data[0]) setForm((f) => ({ ...f, registering_hospital: r.data[0].id }));
    });
  }, []);

  const labels = [t("donor_step1"), t("donor_step2"), t("donor_step3"), t("donor_step4"), t("donor_step5")];

  const nidValid = /^\d{10}$/.test(form.national_id);
  const step0Valid = !!form.full_name.trim() && nidValid && !!form.blood_type && !!form.registering_hospital;

  async function submit() {
    setBusy(true);
    setErr("");
    try {
      const payload = {
        kind: form.kind,
        full_name: form.full_name,
        national_id: form.national_id,
        dob: form.dob || null,
        sex: form.sex,
        blood_type: form.blood_type,
        nationality: form.nationality,
        organs_pledged: form.organs_pledged,
        registering_hospital: form.registering_hospital,
        notes: `${form.cause_of_death}. Family contact: ${form.family_contact_name} ${form.family_contact_phone}. ${form.notes}`,
      };
      await api.post("/coordination/donors/", payload);
      nav("/app/donors");
    } catch (e) {
      const data = e?.response?.data;
      const msg = data?.detail
        || (data && typeof data === "object" ? Object.values(data).flat().join(" ") : "")
        || "Could not register donor. Please try again.";
      setErr(msg);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <PageHeader
        title={t("donor_pathway_deceased")}
        subtitle="Five steps to bring a donor onto JUMP, with full audit trail."
        right={<Button variant="ghost" onClick={onBack}>← {t("donor_change_pathway")}</Button>}
      />

      <ol className="my-7 grid grid-cols-5 gap-2">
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
              <label>Donor kind</label>
              <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
                <option value="deceased_brain">Deceased — Brain Death</option>
                <option value="deceased_cardiac">Deceased — Cardiac Death</option>
                <option value="deceased">Deceased (legacy)</option>
                <option value="pre_registered">Pre-registered (portal)</option>
              </select>
            </div>
            <div>
              <label>Full name</label>
              <input
                value={form.full_name}
                onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                placeholder="e.g. Ahmad Al-Masri"
              />
            </div>
            <div>
              <label>National ID</label>
              <input
                value={form.national_id}
                inputMode="numeric"
                maxLength={10}
                onChange={(e) => setForm({ ...form, national_id: e.target.value.replace(/\D/g, "") })}
                placeholder="10-digit national ID"
              />
              {form.national_id && !nidValid && (
                <p className="text-xs text-[var(--color-danger)] mt-1">National ID must be exactly 10 digits.</p>
              )}
            </div>
            <div>
              <label>Date of birth</label>
              <input type="date" value={form.dob} onChange={(e) => setForm({ ...form, dob: e.target.value })} />
            </div>
            <div>
              <label>Gender</label>
              <select value={form.sex} onChange={(e) => setForm({ ...form, sex: e.target.value })}>
                <option value="">— Select —</option>
                <option value="M">Male</option>
                <option value="F">Female</option>
              </select>
            </div>
            <div>
              <label>Blood type</label>
              <select value={form.blood_type} onChange={(e) => setForm({ ...form, blood_type: e.target.value })}>
                <option value="">— Select —</option>
                {BLOOD_TYPES.map((b) => <option key={b} value={b}>{b}</option>)}
              </select>
            </div>
            <div>
              <label>Nationality</label>
              <input value={form.nationality} onChange={(e) => setForm({ ...form, nationality: e.target.value })} />
            </div>
            <div className="md:col-span-2">
              <label>Registering hospital</label>
              <select value={form.registering_hospital} onChange={(e) => setForm({ ...form, registering_hospital: e.target.value })}>
                {hospitals.map((h) => <option key={h.id} value={h.id}>{h.name_en} · {h.governorate}</option>)}
              </select>
            </div>
          </div>
        )}

        {step === 1 && (
          <div className="grid md:grid-cols-2 gap-4">
            <div className="md:col-span-2">
              <label>Cause of death / context</label>
              <textarea rows={3} value={form.cause_of_death} onChange={(e) => setForm({ ...form, cause_of_death: e.target.value })} />
            </div>
            <div className="md:col-span-2 rounded-xl border border-border p-4 bg-bg">
              <p className="text-sm font-semibold">Required confirmations (deceased donors)</p>
              <ul className="mt-2 text-sm text-muted list-disc list-inside">
                <li>Two independent brain-death exams documented</li>
                <li>Apnea test passed</li>
                <li>Neuro consult recorded in patient timeline</li>
              </ul>
            </div>
          </div>
        )}

        {step === 2 && <OrgansPicker organs={ORGANS} value={form.organs_pledged} onChange={(v) => setForm({ ...form, organs_pledged: v })} />}

        {step === 3 && (
          <div className="grid md:grid-cols-2 gap-4">
            <div>
              <label>Family contact name</label>
              <input value={form.family_contact_name} onChange={(e) => setForm({ ...form, family_contact_name: e.target.value })} />
            </div>
            <div>
              <label>Family contact phone</label>
              <input value={form.family_contact_phone} onChange={(e) => setForm({ ...form, family_contact_phone: e.target.value })} placeholder="+962 7 …" />
            </div>
            <div className="md:col-span-2">
              <label>Notes for MoH coordinator</label>
              <textarea rows={3} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
            </div>
          </div>
        )}

        {step === 4 && (
          <div>
            <p className="text-sm text-muted">Review the registration. The MoH coordinator will be alerted automatically.</p>
            <div className="mt-3 rounded-xl border border-border bg-bg p-4 text-sm space-y-1">
              <p><span className="text-muted">Kind:</span> {form.kind}</p>
              <p><span className="text-muted">Donor:</span> {form.full_name || "—"} · {redactNationalId(form.national_id) || "—"}</p>
              <p><span className="text-muted">Blood type:</span> {form.blood_type || "—"} · <span className="text-muted">Nationality:</span> {form.nationality || "—"}</p>
              <p><span className="text-muted">Hospital:</span> {hospitals.find((h) => String(h.id) === String(form.registering_hospital))?.name_en || "—"}</p>
              <p><span className="text-muted">Organs:</span> {form.organs_pledged.join(", ")}</p>
              <p><span className="text-muted">Cause:</span> {form.cause_of_death}</p>
              <p><span className="text-muted">Family:</span> {form.family_contact_name} {form.family_contact_phone}</p>
            </div>
            <label className="!normal-case !tracking-normal !text-sm flex items-start gap-3 mt-4">
              <input type="checkbox" className="!w-4 !h-4 mt-0.5" checked={form.consent} onChange={(e) => setForm({ ...form, consent: e.target.checked })} />
              <span>I attest that all medical and consent prerequisites have been met under Jordanian organ donation law.</span>
            </label>
          </div>
        )}

        {err && (
          <p className="mt-4 rounded-xl border border-[color-mix(in_oklch,var(--color-danger)_40%,transparent)] bg-[color-mix(in_oklch,var(--color-danger)_12%,var(--color-surface))] px-4 py-3 text-sm text-[var(--color-danger)]">
            {err}
          </p>
        )}

        <div className="mt-6 flex items-center justify-between">
          <Button variant="ghost" onClick={() => setStep(Math.max(0, step - 1))} disabled={step === 0}>{t("back")}</Button>
          {step < 4 ? (
            <Button onClick={() => setStep(Math.min(4, step + 1))} disabled={step === 0 && !step0Valid}>{t("next")} <Icon.ArrowRight /></Button>
          ) : (
            <Button onClick={submit} disabled={!form.consent || busy}>
              {busy ? t("loading") : <>{t("finish")} <Icon.Check /></>}
            </Button>
          )}
        </div>
      </Card>
    </div>
  );
}

/* ---------------- Living donor wizard (5-step) ---------------- */

function LivingDonorWizard({ onBack }) {
  const { t } = useT();
  const nav = useNavigate();
  const [step, setStep] = useState(0);
  const [patients, setPatients] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [form, setForm] = useState({
    donor_patient: "",
    kind: "directed",
    intended_recipient_name: "",
    relationship_to_recipient: "",
    organs_offered: ["kidney"],
    notes: "",
    consent: false,
  });

  useEffect(() => {
    api.get("/patients/").then((r) => setPatients(r.data));
  }, []);

  const labels = [
    t("living_step1"), t("living_step2"), t("living_step3"), t("living_step4"), t("living_step5"),
  ];

  async function submit() {
    setBusy(true);
    setErr("");
    try {
      const payload = {
        donor_patient: Number(form.donor_patient),
        kind: form.kind,
        organs_offered: form.organs_offered,
        relationship_to_recipient: form.relationship_to_recipient,
        intended_recipient_name:
          form.kind === "directed" ? form.intended_recipient_name : "",
      };
      await api.post("/coordination/living-donors/", payload);
      nav("/app/donors");
    } catch (e) {
      const data = e?.response?.data;
      setErr(typeof data === "string" ? data : data?.detail || JSON.stringify(data || { error: e?.message }));
    } finally {
      setBusy(false);
    }
  }

  const canNext = (() => {
    if (step === 0) return !!form.donor_patient;
    if (step === 1) return form.kind === "altruistic" || (!!form.intended_recipient_name.trim() && !!form.relationship_to_recipient.trim());
    if (step === 2) return form.organs_offered.length > 0;
    return true;
  })();

  return (
    <div>
      <PageHeader
        title={t("donor_pathway_living")}
        subtitle={t("living_sub")}
        right={<Button variant="ghost" onClick={onBack}>← {t("donor_change_pathway")}</Button>}
      />

      <ol className="my-7 grid grid-cols-5 gap-2">
        {labels.map((label, i) => (
          <li key={i} className={`rounded-xl border px-3 py-2 ${i <= step ? "border-[color-mix(in_oklch,var(--color-primary)_45%,transparent)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]" : "border-border bg-surface text-muted"}`}>
            <p className="text-[0.6rem] uppercase tracking-widest">Step {i + 1}</p>
            <p className="text-sm font-semibold">{label}</p>
          </li>
        ))}
      </ol>

      <Card>
        {step === 0 && (
          <div className="grid gap-4">
            <div>
              <label>{t("living_donor_patient")}</label>
              <select value={form.donor_patient} onChange={(e) => setForm({ ...form, donor_patient: e.target.value })}>
                <option value="">— {t("living_select_patient")} —</option>
                {patients.map((p) => <option key={p.id} value={p.id}>{p.full_name_en} · {redactNationalId(p.national_id)}</option>)}
              </select>
              <p className="text-xs text-muted mt-1">{t("living_donor_patient_hint")}</p>
            </div>
          </div>
        )}

        {step === 1 && (
          <div className="grid gap-4">
            <div>
              <label>{t("living_kind")}</label>
              <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
                <option value="directed">Directed — to a specific recipient</option>
                <option value="altruistic">Altruistic — matched by MoH</option>
              </select>
            </div>
            {form.kind === "directed" && (
              <>
                <div>
                  <label>Intended recipient — full name (if known)</label>
                  <input
                    type="text"
                    value={form.intended_recipient_name}
                    onChange={(e) => setForm({ ...form, intended_recipient_name: e.target.value })}
                    placeholder="e.g. Mohammad Al-Khalidi"
                  />
                  <p className="text-xs text-muted mt-1">
                    If the recipient is already registered in JUMP, their file will be linked
                    by the MoH coordinator after approval.
                  </p>
                </div>
                <div>
                  <label>Relationship to recipient</label>
                  <input
                    type="text"
                    value={form.relationship_to_recipient}
                    onChange={(e) => setForm({ ...form, relationship_to_recipient: e.target.value })}
                    placeholder="e.g. Sibling, Spouse, Parent"
                  />
                </div>
              </>
            )}
          </div>
        )}

        {step === 2 && (
          <OrgansPicker
            organs={LIVING_ORGANS}
            value={form.organs_offered}
            onChange={(v) => setForm({ ...form, organs_offered: v })}
            label={t("living_organs_label")}
          />
        )}

        {step === 3 && (
          <div className="grid gap-4">
            <div>
              <label>{t("living_notes")}</label>
              <textarea rows={4} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
            </div>
            <div className="rounded-xl border border-border p-4 bg-bg text-sm text-muted">
              <p className="font-semibold text-text mb-1">{t("living_workup_heading")}</p>
              <ul className="list-disc list-inside space-y-1">
                <li>Blood typing & HLA</li>
                <li>Creatinine / GFR</li>
                <li>CT abdomen + Kidney/Liver ultrasound</li>
                <li>Cardiac echo</li>
                <li>Psychological evaluation</li>
              </ul>
            </div>
          </div>
        )}

        {step === 4 && (
          <div>
            <p className="text-sm text-muted">{t("living_review_sub")}</p>
            <div className="mt-3 rounded-xl border border-border bg-bg p-4 text-sm space-y-1">
              <p><span className="text-muted">{t("living_donor_patient")}:</span> {patients.find((p) => String(p.id) === String(form.donor_patient))?.full_name_en || "—"}</p>
              <p><span className="text-muted">{t("living_kind")}:</span> {form.kind}</p>
              {form.kind === "directed" && (
                <>
                  <p><span className="text-muted">Intended recipient:</span> {form.intended_recipient_name || "—"}</p>
                  <p><span className="text-muted">Relationship:</span> {form.relationship_to_recipient || "—"}</p>
                </>
              )}
              <p><span className="text-muted">Organs:</span> {form.organs_offered.join(", ")}</p>
            </div>
            <label className="!normal-case !tracking-normal !text-sm flex items-start gap-3 mt-4">
              <input type="checkbox" className="!w-4 !h-4 mt-0.5" checked={form.consent} onChange={(e) => setForm({ ...form, consent: e.target.checked })} />
              <span>{t("living_consent")}</span>
            </label>
            {err && <p className="mt-3 text-sm text-[var(--color-danger)]">{err}</p>}
          </div>
        )}

        <div className="mt-6 flex items-center justify-between">
          <Button variant="ghost" onClick={() => setStep(Math.max(0, step - 1))} disabled={step === 0}>{t("back")}</Button>
          {step < 4 ? (
            <Button onClick={() => setStep(Math.min(4, step + 1))} disabled={!canNext}>{t("next")} <Icon.ArrowRight /></Button>
          ) : (
            <Button onClick={submit} disabled={!form.consent || busy}>
              {busy ? t("loading") : <>{t("finish")} <Icon.Check /></>}
            </Button>
          )}
        </div>
      </Card>
    </div>
  );
}

function OrgansPicker({ organs, value, onChange, label }) {
  return (
    <div>
      <p className="text-sm text-muted mb-3">{label || "Tap to toggle each organ pledged for retrieval."}</p>
      <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
        {organs.map((o) => {
          const on = value.includes(o);
          return (
            <button
              key={o}
              type="button"
              onClick={() => onChange(on ? value.filter((x) => x !== o) : [...value, o])}
              className={`rounded-xl border px-4 py-4 text-left transition ${on ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))]" : "border-border hover:border-[color-mix(in_oklch,var(--color-primary)_35%,transparent)]"}`}
            >
              <span className="display font-semibold capitalize">{o}</span>
              {on && <Badge tone="success" className="ml-2">Pledged</Badge>}
            </button>
          );
        })}
      </div>
    </div>
  );
}

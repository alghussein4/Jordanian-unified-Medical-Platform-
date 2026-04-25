import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../lib/api";
import { Card, Button, PageHeader, Badge } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";

const ORGANS = ["heart","liver","kidney","lungs","pancreas","cornea"];

export default function NewDonor() {
  const { t } = useT();
  const nav = useNavigate();
  const [step, setStep] = useState(0);
  const [hospitals, setHospitals] = useState([]);
  const [patients, setPatients] = useState([]);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({
    kind: "deceased",
    patient_id: "",
    cause_of_death: "Cerebrovascular accident — brainstem haemorrhage",
    organs_pledged: ["heart","liver","kidney","lungs","cornea"],
    family_contact_name: "",
    family_contact_phone: "",
    notes: "",
    consent: false,
    registering_hospital: "",
  });

  useEffect(() => {
    Promise.all([
      api.get("/hospitals").then((r) => {
        setHospitals(r.data);
        if (r.data[0]) setForm((f) => ({ ...f, registering_hospital: r.data[0].id }));
      }),
      api.get("/patients/").then((r) => {
        setPatients(r.data);
        if (r.data[0]) setForm((f) => ({ ...f, patient_id: r.data[0].id }));
      }),
    ]);
  }, []);

  const labels = [t("donor_step1"), t("donor_step2"), t("donor_step3"), t("donor_step4"), t("donor_step5")];

  async function submit() {
    setBusy(true);
    try {
      const payload = {
        kind: form.kind,
        patient_id: form.patient_id || null,
        organs_pledged: form.organs_pledged,
        registering_hospital: form.registering_hospital,
        notes: `${form.cause_of_death}. Family contact: ${form.family_contact_name} ${form.family_contact_phone}. ${form.notes}`,
      };
      await api.post("/coordination/donors/", payload);
      nav("/app/donors");
    } finally { setBusy(false); }
  }

  return (
    <div>
      <PageHeader title={t("donor_register")} subtitle="Five steps to bring a donor onto JUMP, with full audit trail." />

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
              <select value={form.kind} onChange={(e)=>setForm({...form, kind: e.target.value})}>
                <option value="deceased">Deceased</option>
                <option value="living">Living</option>
                <option value="pre_registered">Pre-registered (portal)</option>
              </select>
            </div>
            <div>
              <label>Linked patient (optional)</label>
              <select value={form.patient_id} onChange={(e)=>setForm({...form, patient_id: e.target.value})}>
                <option value="">— None —</option>
                {patients.map((p)=> <option key={p.id} value={p.id}>{p.full_name_en} · {p.national_id}</option>)}
              </select>
            </div>
            <div className="md:col-span-2">
              <label>Registering hospital</label>
              <select value={form.registering_hospital} onChange={(e)=>setForm({...form, registering_hospital: e.target.value})}>
                {hospitals.map((h)=> <option key={h.id} value={h.id}>{h.name_en} · {h.governorate}</option>)}
              </select>
            </div>
          </div>
        )}

        {step === 1 && (
          <div className="grid md:grid-cols-2 gap-4">
            <div className="md:col-span-2">
              <label>Cause of death / context</label>
              <textarea rows={3} value={form.cause_of_death} onChange={(e)=>setForm({...form, cause_of_death: e.target.value})} />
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

        {step === 2 && (
          <div>
            <p className="text-sm text-muted mb-3">Tap to toggle each organ pledged for retrieval.</p>
            <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
              {ORGANS.map((o) => {
                const on = form.organs_pledged.includes(o);
                return (
                  <button key={o} type="button" onClick={()=>setForm({
                    ...form,
                    organs_pledged: on ? form.organs_pledged.filter((x)=>x !== o) : [...form.organs_pledged, o],
                  })}
                    className={`rounded-xl border px-4 py-4 text-left transition ${on ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))]" : "border-border hover:border-[color-mix(in_oklch,var(--color-primary)_35%,transparent)]"}`}
                  >
                    <span className="display font-semibold capitalize">{o}</span>
                    {on && <Badge tone="success" className="ml-2">Pledged</Badge>}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {step === 3 && (
          <div className="grid md:grid-cols-2 gap-4">
            <div>
              <label>Family contact name</label>
              <input value={form.family_contact_name} onChange={(e)=>setForm({...form, family_contact_name: e.target.value})} />
            </div>
            <div>
              <label>Family contact phone</label>
              <input value={form.family_contact_phone} onChange={(e)=>setForm({...form, family_contact_phone: e.target.value})} placeholder="+962 7 …" />
            </div>
            <div className="md:col-span-2">
              <label>Notes for MoH coordinator</label>
              <textarea rows={3} value={form.notes} onChange={(e)=>setForm({...form, notes: e.target.value})} />
            </div>
          </div>
        )}

        {step === 4 && (
          <div>
            <p className="text-sm text-muted">Review the registration. The MoH coordinator will be alerted automatically.</p>
            <div className="mt-3 rounded-xl border border-border bg-bg p-4 text-sm space-y-1">
              <p><span className="text-muted">Kind:</span> {form.kind}</p>
              <p><span className="text-muted">Hospital:</span> {hospitals.find((h)=>String(h.id)===String(form.registering_hospital))?.name_en || "—"}</p>
              <p><span className="text-muted">Linked patient:</span> {patients.find((p)=>String(p.id)===String(form.patient_id))?.full_name_en || "—"}</p>
              <p><span className="text-muted">Organs:</span> {form.organs_pledged.join(", ")}</p>
              <p><span className="text-muted">Cause:</span> {form.cause_of_death}</p>
              <p><span className="text-muted">Family:</span> {form.family_contact_name} {form.family_contact_phone}</p>
            </div>
            <label className="!normal-case !tracking-normal !text-sm flex items-start gap-3 mt-4">
              <input type="checkbox" className="!w-4 !h-4 mt-0.5" checked={form.consent} onChange={(e)=>setForm({...form, consent: e.target.checked})} />
              <span>I attest that all medical and consent prerequisites have been met under Jordanian organ donation law.</span>
            </label>
          </div>
        )}

        <div className="mt-6 flex items-center justify-between">
          <Button variant="ghost" onClick={()=>setStep(Math.max(0, step - 1))} disabled={step === 0}>{t("back")}</Button>
          {step < 4 ? (
            <Button onClick={()=>setStep(Math.min(4, step + 1))}>{t("next")} <Icon.ArrowRight /></Button>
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

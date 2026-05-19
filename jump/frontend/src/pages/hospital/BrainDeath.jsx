import { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { api } from "../../lib/api";
import { Card, Button, PageHeader, Badge, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useAuth } from "../../lib/auth";
import { useT } from "../../lib/i18n";
import { fmtDateTime } from "../../lib/format";
import { dateKeyDown } from "../../lib/validate";

function isoNow() {
  const d = new Date();
  d.setMilliseconds(0);
  const off = d.getTimezoneOffset();
  return new Date(d.getTime() - off * 60000).toISOString().slice(0, 16);
}

const EMPTY = {
  gcs_score: 3,
  apnea_test_result: "pending",
  confirmed_by_neurologist_1: null,
  confirmed_at_1: null,
  confirmed_by_neurologist_2: null,
  confirmed_at_2: null,
  time_of_declaration: null,
  certifying_hospital: null,
};

export default function BrainDeath() {
  const { patientId } = useParams();
  const { user } = useAuth();
  const { t } = useT();
  const nav = useNavigate();

  const [loading, setLoading] = useState(true);
  const [patient, setPatient] = useState(null);
  const [hospitals, setHospitals] = useState([]);
  const [form, setForm] = useState({ ...EMPTY });
  const [recordId, setRecordId] = useState(null);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const [savedFlag, setSavedFlag] = useState(false);

  async function load() {
    setLoading(true);
    setErr("");
    try {
      const [p, h] = await Promise.all([
        api.get(`/patients/${patientId}/`),
        api.get("/hospitals"),
      ]);
      setPatient(p.data);
      setHospitals(h.data);
      try {
        const bd = await api.get(`/coordination/brain-death/by-patient/${patientId}/`);
        const d = bd.data;
        setRecordId(d.id);
        setForm({
          gcs_score: d.gcs_score ?? 3,
          apnea_test_result: d.apnea_test_result || "pending",
          confirmed_by_neurologist_1: d.confirmed_by_neurologist_1 || null,
          confirmed_at_1: d.confirmed_at_1 ? d.confirmed_at_1.slice(0, 16) : null,
          confirmed_by_neurologist_2: d.confirmed_by_neurologist_2 || null,
          confirmed_at_2: d.confirmed_at_2 ? d.confirmed_at_2.slice(0, 16) : null,
          time_of_declaration: d.time_of_declaration ? d.time_of_declaration.slice(0, 16) : null,
          certifying_hospital: d.certifying_hospital || (user?.hospital?.id ?? null),
        });
      } catch {
        setRecordId(null);
        setForm({ ...EMPTY, certifying_hospital: user?.hospital?.id ?? null });
      }
    } catch (e) {
      setErr(e?.response?.data?.detail || "Could not load patient.");
    } finally {
      setLoading(false);
    }
  }

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [patientId]);

  function confirmAs(slot) {
    const now = isoNow();
    if (slot === 1) {
      setForm((f) => ({ ...f, confirmed_by_neurologist_1: user.id, confirmed_at_1: f.confirmed_at_1 || now }));
    } else {
      setForm((f) => ({ ...f, confirmed_by_neurologist_2: user.id, confirmed_at_2: f.confirmed_at_2 || now }));
    }
  }

  function clearSlot(slot) {
    if (slot === 1) setForm((f) => ({ ...f, confirmed_by_neurologist_1: null, confirmed_at_1: null }));
    else setForm((f) => ({ ...f, confirmed_by_neurologist_2: null, confirmed_at_2: null }));
  }

  async function save() {
    setSaving(true);
    setErr("");
    setSavedFlag(false);
    try {
      const payload = {
        patient: Number(patientId),
        gcs_score: form.gcs_score === "" ? null : Number(form.gcs_score),
        apnea_test_result: form.apnea_test_result,
        confirmed_by_neurologist_1: form.confirmed_by_neurologist_1,
        confirmed_at_1: form.confirmed_at_1 ? new Date(form.confirmed_at_1).toISOString() : null,
        confirmed_by_neurologist_2: form.confirmed_by_neurologist_2,
        confirmed_at_2: form.confirmed_at_2 ? new Date(form.confirmed_at_2).toISOString() : null,
        time_of_declaration: form.time_of_declaration ? new Date(form.time_of_declaration).toISOString() : null,
        certifying_hospital: form.certifying_hospital,
      };
      let r;
      if (recordId) {
        r = await api.patch(`/coordination/brain-death/${recordId}/`, payload);
      } else {
        r = await api.post(`/coordination/brain-death/`, payload);
        setRecordId(r.data.id);
      }
      setSavedFlag(true);
      await load();
    } catch (e) {
      const data = e?.response?.data;
      setErr(typeof data === "string" ? data : data?.detail || JSON.stringify(data || { error: e?.message }));
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <div className="p-6"><LoadingBlock /></div>;
  if (!patient) return <Card><p className="text-sm text-muted">{err}</p></Card>;

  // Round 3: lock state — derive who can write.
  const locked = !!patient.brain_death_assessment_locked;
  const assignedIds = [patient.assigned_neurologist_1, patient.assigned_neurologist_2].filter(Boolean);
  const isAssignedNeurologist = assignedIds.includes(user.id);
  const canWrite = !locked || isAssignedNeurologist || user.role === "MOH";
  const lockedReadOnly = locked && !canWrite;

  const stepDone = {
    gcs: form.gcs_score !== null && Number(form.gcs_score) <= 8,
    apnea: form.apnea_test_result === "pass",
    n1: !!form.confirmed_at_1 && !!form.confirmed_by_neurologist_1,
    n2: !!form.confirmed_at_2 && !!form.confirmed_by_neurologist_2,
    declaration: !!form.time_of_declaration,
  };
  const allDone = Object.values(stepDone).every(Boolean);
  const slotsAreDistinct =
    !form.confirmed_by_neurologist_1 ||
    !form.confirmed_by_neurologist_2 ||
    form.confirmed_by_neurologist_1 !== form.confirmed_by_neurologist_2;

  return (
    <div>
      <PageHeader
        title={t("bd_title")}
        subtitle={`${patient.full_name_en} · ${patient.national_id}`}
        right={
          <div className="flex gap-2">
            <Button variant="ghost" onClick={() => nav(`/app/patients/${patientId}`)}>{t("back")}</Button>
            {canWrite && (
              <Button onClick={save} disabled={saving}>
                {saving ? t("loading") : <>{recordId ? t("bd_update") : t("bd_create")} <Icon.Check /></>}
              </Button>
            )}
          </div>
        }
      />

      {locked && (
        <Card className="mb-4 border-[color-mix(in_oklch,var(--teal)_45%,transparent)] bg-[color-mix(in_oklch,var(--teal)_8%,var(--color-surface))]">
          <p className="text-sm font-semibold">{t("bd_locked_banner")}</p>
          <p className="text-xs text-muted mt-1">
            {t("bd_locked_assigned")}: {patient.assigned_neurologist_1_name || `User #${patient.assigned_neurologist_1}`}
            {" · "}
            {patient.assigned_neurologist_2_name || `User #${patient.assigned_neurologist_2}`}
          </p>
          {lockedReadOnly && (
            <p className="text-sm text-[var(--color-warning)] mt-2">{t("bd_unauthorised")}</p>
          )}
          {isAssignedNeurologist && !allDone && (
            <p className="text-sm text-[var(--teal)] mt-2">{t("bd_neuro_can_edit")}</p>
          )}
        </Card>
      )}

      {savedFlag && (
        <Card className="mb-4 border-[color-mix(in_oklch,var(--color-success)_45%,transparent)]">
          <p className="text-sm">{t("bd_saved")} {allDone && <Badge tone="success" className="ml-2">{t("bd_complete")}</Badge>}</p>
        </Card>
      )}
      {err && <Card className="mb-4 text-sm text-[var(--color-danger)]">{err}</Card>}
      {!slotsAreDistinct && (
        <Card className="mb-4 text-sm text-[var(--color-warning)]">{t("bd_same_user_warn")}</Card>
      )}

      <fieldset disabled={!canWrite} className={!canWrite ? "opacity-70" : ""}>
        <div className="grid lg:grid-cols-2 gap-4">
          <Card>
            <h3 className="font-semibold mb-3">{t("bd_clinical")}</h3>
            <div className="grid sm:grid-cols-2 gap-4">
              <div>
                <label>{t("bd_gcs")}</label>
                <input
                  type="number" min="3" max="15"
                  value={form.gcs_score ?? ""}
                  onChange={(e) => setForm({ ...form, gcs_score: e.target.value })}
                />
                <p className="text-xs text-muted mt-1">{t("bd_gcs_hint")}</p>
              </div>
              <div>
                <label>{t("bd_apnea")}</label>
                <select value={form.apnea_test_result} onChange={(e) => setForm({ ...form, apnea_test_result: e.target.value })}>
                  <option value="pending">Pending</option>
                  <option value="pass">Pass</option>
                  <option value="fail">Fail</option>
                </select>
              </div>
              <div className="sm:col-span-2">
                <label>{t("bd_certifying_hospital")}</label>
                <select
                  value={form.certifying_hospital || ""}
                  onChange={(e) => setForm({ ...form, certifying_hospital: e.target.value ? Number(e.target.value) : null })}
                >
                  <option value="">— Select hospital —</option>
                  {hospitals.map((h) => <option key={h.id} value={h.id}>{h.name_en} · {h.governorate}</option>)}
                </select>
              </div>
              <div className="sm:col-span-2">
                <label>{t("bd_declaration_time")}</label>
                <input
                  type="datetime-local"
                  value={form.time_of_declaration || ""}
                  onKeyDown={dateKeyDown}
                  onChange={(e) => setForm({ ...form, time_of_declaration: e.target.value || null })}
                />
              </div>
            </div>
          </Card>

          <Card>
            <h3 className="font-semibold mb-3">{t("bd_two_neuro")}</h3>
            <div className="space-y-3">
              <NeuroSlot
                num={1}
                uname={form.confirmed_by_neurologist_1 ? (form.confirmed_by_neurologist_1 === user.id ? user.full_name : (patient.assigned_neurologist_1_name && form.confirmed_by_neurologist_1 === patient.assigned_neurologist_1 ? patient.assigned_neurologist_1_name : `User #${form.confirmed_by_neurologist_1}`)) : null}
                when={form.confirmed_at_1}
                onConfirm={() => confirmAs(1)}
                onClear={() => clearSlot(1)}
                meId={user.id}
                t={t}
                disabled={!canWrite || form.confirmed_by_neurologist_2 === user.id}
                disabledReason={form.confirmed_by_neurologist_2 === user.id ? t("bd_same_user_warn") : null}
              />
              <NeuroSlot
                num={2}
                uname={form.confirmed_by_neurologist_2 ? (form.confirmed_by_neurologist_2 === user.id ? user.full_name : (patient.assigned_neurologist_2_name && form.confirmed_by_neurologist_2 === patient.assigned_neurologist_2 ? patient.assigned_neurologist_2_name : `User #${form.confirmed_by_neurologist_2}`)) : null}
                when={form.confirmed_at_2}
                onConfirm={() => confirmAs(2)}
                onClear={() => clearSlot(2)}
                meId={user.id}
                t={t}
                disabled={!canWrite || form.confirmed_by_neurologist_1 === user.id}
                disabledReason={form.confirmed_by_neurologist_1 === user.id ? t("bd_same_user_warn") : null}
              />
            </div>
          </Card>

          <Card className="lg:col-span-2">
            <h3 className="font-semibold mb-3">{t("bd_checklist")}</h3>
            <ul className="grid sm:grid-cols-2 lg:grid-cols-3 gap-2">
              <ChecklistItem ok={stepDone.gcs} label={t("bd_step_gcs")} />
              <ChecklistItem ok={stepDone.apnea} label={t("bd_step_apnea")} />
              <ChecklistItem ok={stepDone.n1} label={t("bd_step_n1")} />
              <ChecklistItem ok={stepDone.n2} label={t("bd_step_n2")} />
              <ChecklistItem ok={stepDone.declaration} label={t("bd_step_declaration")} />
              <ChecklistItem ok={allDone} label={t("bd_step_complete")} />
            </ul>
          </Card>
        </div>
      </fieldset>
    </div>
  );
}

function NeuroSlot({ num, uname, when, onConfirm, onClear, t, disabled, disabledReason }) {
  const done = !!uname && !!when;
  return (
    <div className={`rounded-xl border p-3 ${done ? "border-[color-mix(in_oklch,var(--color-success)_30%,transparent)] bg-[color-mix(in_oklch,var(--color-success)_8%,var(--color-surface))]" : "border-border bg-bg"}`}>
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="text-xs uppercase tracking-widest text-muted">{t("bd_neuro_n")} {num}</p>
          <p className="font-medium mt-0.5">{uname || t("bd_not_confirmed")}</p>
          <p className="text-xs text-muted">{when ? fmtDateTime(when) : "—"}</p>
        </div>
        <div className="flex gap-2">
          {done ? (
            <Button size="sm" variant="ghost" onClick={onClear} disabled={disabled} title={disabledReason || ""}>{t("bd_clear")}</Button>
          ) : (
            <Button size="sm" onClick={onConfirm} disabled={disabled} title={disabledReason || ""}>{t("bd_i_confirm")}</Button>
          )}
        </div>
      </div>
      {disabled && disabledReason && (
        <p className="text-xs text-[var(--color-warning)] mt-2">{disabledReason}</p>
      )}
    </div>
  );
}

function ChecklistItem({ ok, label }) {
  return (
    <li className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-sm ${ok ? "border-[color-mix(in_oklch,var(--color-success)_30%,transparent)] text-[var(--color-success)]" : "border-border text-muted"}`}>
      <span className="font-bold">{ok ? "✓" : "○"}</span> {label}
    </li>
  );
}

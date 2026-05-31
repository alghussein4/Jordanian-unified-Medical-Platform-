import { useEffect, useRef, useState, useCallback } from "react";
import { useParams } from "react-router-dom";
import { api, fetchClientConfig } from "../../lib/api";
import { Card, BloodPill, Badge, PageHeader, Button, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { useAuth } from "../../lib/auth";
import { fmtDate, fmtDateTime } from "../../lib/format";
import { CLINICAL_NOTE_BODY_MAX_LENGTH_FALLBACK } from "../../lib/validate";
import UrgencyBadge from "../../components/UrgencyBadge";

const TABS = [
  { key: "overview",   tk: "pd_tab_overview" },
  { key: "notes",      tk: "pd_tab_notes" },
  { key: "labs",       tk: "pd_tab_labs" },
  { key: "imaging",    tk: "pd_tab_imaging" },
  { key: "documents",  tk: "pd_tab_documents" },
  { key: "diagnoses",  tk: "pd_tab_diagnoses" },
  { key: "graft",      label: "Graft Health" },
  { key: "donor",      tk: "pd_tab_donor" },
];

const GRAFT_TONE = {
  excellent: "success",
  good: "success",
  monitor: "info",
  at_risk: "warning",
  critical: "danger",
};

const verdictTone = (v) => {
  switch (v) {
    case "suitable":
    case "viable":
      return "success";
    case "caution":
    case "marginal":
      return "warning";
    case "not_suitable":
      return "danger";
    default:
      return "muted";
  }
};

const DONOR_STATUS_TONE = {
  not_donor: "muted",
  pre_registered_donor: "info",
  living_donor_candidate: "info",
  in_workup: "warning",
  awaiting_moh_approval: "warning",
  approved_donor: "success",
  brain_death_suspected: "warning",
  brain_death_confirmed: "danger",
  recovery_complete: "success",
  withdrawn: "muted",
};

export default function PatientDetail() {
  const { id } = useParams();
  const { t } = useT();
  const { user } = useAuth();
  const [showAssign, setShowAssign] = useState(false);
  const [patient, setPatient] = useState(null);
  const [docs, setDocs] = useState([]);
  const [viability, setViability] = useState([]);
  const [history, setHistory] = useState([]);
  const [brainDeath, setBrainDeath] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState("overview");
  const [genResult, setGenResult] = useState(null);
  const [generating, setGenerating] = useState(false);
  const [genErr, setGenErr] = useState("");
  const fileRef = useRef(null);

  async function refresh() {
    setLoading(true);
    try {
      const [p, d, v, h] = await Promise.all([
        api.get(`/patients/${id}/`),
        api.get("/records/documents/"),
        api.get(`/records/viability/${id}`).catch(() => ({ data: [] })),
        api.get(`/patients/${id}/history/`).catch(() => ({ data: [] })),
      ]);
      setPatient(p.data);
      const list = Array.isArray(d.data) ? d.data : d.data.results || [];
      setDocs(list.filter((x) => x.patient === Number(id) || x.patient_id === Number(id)));
      setViability(Array.isArray(v.data) ? v.data : []);
      setHistory(Array.isArray(h.data) ? h.data : h.data.results || []);
      try {
        const bd = await api.get(`/coordination/brain-death/by-patient/${id}/`);
        setBrainDeath(bd.data);
      } catch {
        setBrainDeath(null);
      }
    } catch (e) {
      setError(e?.response?.status === 404 ? "not_found" : "error");
    } finally {
      setLoading(false);
    }
  }

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { refresh(); }, [id]);

  async function generatePatientFile(files) {
    if (!files || !files.length) return;
    setGenerating(true);
    setGenErr("");
    setGenResult(null);
    try {
      const fd = new FormData();
      fd.append("patient_id", id);
      Array.from(files).forEach((f) => fd.append("files", f));
      const { data } = await api.post("/records/patient-file/generate/", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setGenResult(data);
      await refresh();
    } catch (e) {
      setGenErr(e?.response?.data?.detail || t("pd_gen_err"));
    } finally {
      setGenerating(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  if (loading) return <div className="p-6"><LoadingBlock /></div>;
  if (error) {
    return (
      <Card padded>
        <p className="text-muted">
          {error === "not_found" ? "Patient not found." : "Could not load patient details. Please try again."}
        </p>
        <Button to="/app/patients" className="mt-3">{t("back")}</Button>
      </Card>
    );
  }
  if (!patient) return null;

  const docKind = (d) => (d.kind || d.document_type || "").toLowerCase();
  const isLab = (d) => /lab|cbc|chemistry|panel|result/.test(docKind(d));
  const isImaging = (d) => /imag|ct|mri|x[-_ ]?ray|ultrasound|us|radio/.test(docKind(d));
  const labDocs = docs.filter(isLab);
  const imagingDocs = docs.filter(isImaging);
  const diagnoses = history.filter((h) => /diagnos/i.test(h.kind || ""));
  const donorStatus = patient.donor_status || "not_donor";
  const donorAlert = patient.pre_registered_donor_alert;

  return (
    <div>
      <PageHeader
        title={patient.full_name_en}
        subtitle={<span className="ar text-muted">{patient.full_name_ar}</span>}
        right={
          <div className="flex gap-2">
            <Button variant="ghost" to="/app/patients">{t("back")}</Button>
            <Button onClick={() => fileRef.current?.click()} disabled={generating}>
              <Icon.Brain /> {generating ? t("pd_gen_running") : t("pd_gen_btn")}
            </Button>
            <input
              ref={fileRef}
              type="file"
              multiple
              hidden
              onChange={(e) => generatePatientFile(e.target.files)}
            />
          </div>
        }
      />

      {donorAlert && (
        <Card className="mb-4 border-[color-mix(in_oklch,var(--color-success)_45%,transparent)]">
          <div className="flex items-start gap-3">
            <span className="rounded-xl p-2 bg-[color-mix(in_oklch,var(--color-success)_18%,var(--color-surface))] text-[var(--color-success)] border border-[color-mix(in_oklch,var(--color-success)_28%,transparent)]">
              <Icon.Donor />
            </span>
            <div>
              <p className="font-semibold">{t("pd_pre_reg_alert")}</p>
              <p className="text-sm text-muted mt-0.5">
                {t("pd_pre_reg_organs")}:{" "}
                <span className="font-medium text-text">
                  {(patient.organs_pledged || []).join(", ") || "—"}
                </span>
              </p>
            </div>
          </div>
        </Card>
      )}

      {genResult && (
        <Card className="mb-4 border-[color-mix(in_oklch,var(--color-primary)_45%,transparent)]">
          <div className="flex items-start gap-3">
            <span className="rounded-xl p-2 bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)] border border-[color-mix(in_oklch,var(--color-primary)_28%,transparent)]">
              <Icon.Check />
            </span>
            <div className="flex-1">
              <p className="font-semibold">{t("pd_gen_done")}</p>
              <p className="text-sm text-muted mt-0.5">
                {t("pd_gen_records")}: <b>{genResult.records_created ?? 0}</b> ·{" "}
                {t("pd_gen_alerts")}: <b>{(genResult.medical_alerts || []).length}</b>
              </p>
              {(genResult.medical_alerts || []).length > 0 && (
                <ul className="mt-3 space-y-2">
                  {genResult.medical_alerts.map((a, i) => (
                    <li key={i} className="text-sm flex items-start gap-2">
                      <Badge tone={a.severity === "high" ? "danger" : a.severity === "medium" ? "warning" : "info"}>
                        {a.severity || "info"}
                      </Badge>
                      <span>{a.message || a.note || JSON.stringify(a)}</span>
                    </li>
                  ))}
                </ul>
              )}
              <button
                className="mt-3 text-xs text-muted hover:underline"
                onClick={() => setGenResult(null)}
              >
                {t("users_dismiss")}
              </button>
            </div>
          </div>
        </Card>
      )}
      {genErr && <Card className="mb-4 text-sm text-[var(--color-danger)]">{genErr}</Card>}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4">
        <Card padded>
          <p className="text-xs uppercase tracking-wider text-muted mb-2">National ID</p>
          <p className="mono text-sm">{patient.national_id}</p>
        </Card>
        <Card padded>
          <p className="text-xs uppercase tracking-wider text-muted mb-2">Blood / Sex / DOB</p>
          <div className="flex items-center gap-3">
            <BloodPill type={patient.blood_type} />
            <span className="text-sm">{patient.sex}</span>
            <span className="text-sm text-muted">{fmtDate(patient.dob)}</span>
          </div>
        </Card>
        <Card padded>
          <p className="text-xs uppercase tracking-wider text-muted mb-2">{t("pd_donor_status")}</p>
          <Badge tone={DONOR_STATUS_TONE[donorStatus] || "muted"}>
            {String(donorStatus).replace(/_/g, " ")}
          </Badge>
        </Card>
        <Card padded>
          <p className="text-xs uppercase tracking-wider text-muted mb-2">Urgency</p>
          <UrgencyBadge urgency={patient.urgency} size="md" />
        </Card>
      </div>

      {/* Critical urgency alert banner */}
      {(patient.urgency === "critical" || patient.critical_notes_count > 0) && (
        <div className="flex items-start gap-3 rounded-2xl border px-5 py-4 mb-4
          border-[color-mix(in_oklch,var(--color-danger)_30%,transparent)]
          bg-[color-mix(in_oklch,var(--color-danger)_10%,var(--color-surface))]
          text-[var(--color-danger)]">
          <span className="animate-pulse mt-0.5 shrink-0 w-2.5 h-2.5 rounded-full bg-[var(--color-danger)]" />
          <div>
            <p className="font-semibold text-sm leading-none">Critical Urgency Patient</p>
            <p className="text-xs mt-1 opacity-80">
              {patient.urgency === "critical" ? "This patient is flagged as critical urgency. " : ""}
              {patient.critical_notes_count > 0 ? `${patient.critical_notes_count} critical clinical note(s) on file — review immediately.` : ""}
            </p>
          </div>
          <button onClick={() => setTab("notes")}
            className="ml-auto text-xs font-semibold underline underline-offset-2 shrink-0">
            View Notes
          </button>
        </div>
      )}

      <div className="flex flex-wrap gap-2 mb-4">
        {TABS.map((tb) => (
          <button
            key={tb.key}
            onClick={() => setTab(tb.key)}
            className={`rounded-full border px-4 py-2 text-sm transition ${
              tab === tb.key
                ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]"
                : "border-border hover:bg-elevated"
            }`}
          >
            {tb.label || t(tb.tk)}
          </button>
        ))}
      </div>

      {tab === "overview" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <Card padded>
            <div className="flex items-center justify-between mb-3">
              <h3 className="font-semibold">{t("intel_viability")}</h3>
              <Badge tone="muted">{viability.length}</Badge>
            </div>
            {viability.length === 0 ? (
              <p className="text-sm text-muted">No assessments on file.</p>
            ) : (
              <ul className="space-y-2">
                {viability.map((v) => (
                  <li key={v.id} className="flex items-center justify-between border-b border-border last:border-0 pb-2">
                    <div>
                      <p className="text-sm font-medium capitalize">{v.organ}</p>
                      {v.rationale && <p className="text-xs text-muted">{v.rationale}</p>}
                    </div>
                    <Badge tone={verdictTone(v.verdict)}>{(v.verdict || "—").replace(/_/g, " ")}</Badge>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card padded>
            <div className="flex items-center justify-between mb-3">
              <h3 className="font-semibold">{t("pd_history_summary")}</h3>
              <Badge tone="muted">{history.length}</Badge>
            </div>
            {history.length === 0 ? (
              <p className="text-sm text-muted">No history entries yet.</p>
            ) : (
              <ul className="space-y-2 max-h-64 overflow-y-auto">
                {history.slice(0, 8).map((h) => (
                  <li key={h.id} className="border-b border-border last:border-0 pb-2">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-sm font-medium">{h.title || h.kind}</p>
                      <Badge tone="muted">{h.kind}</Badge>
                    </div>
                    {h.body && <p className="text-xs text-muted mt-0.5 line-clamp-2">{h.body}</p>}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      )}

      {tab === "notes" && (
        <ClinicalNotesPanel patientId={id} user={user} />
      )}

      {tab === "labs" && <DocList docs={labDocs} emptyKey="pd_empty_labs" />}
      {tab === "imaging" && <DocList docs={imagingDocs} emptyKey="pd_empty_imaging" />}
      {tab === "documents" && <DocList docs={docs} emptyKey="pd_empty_docs" />}

      {tab === "diagnoses" && (
        <Card padded>
          {diagnoses.length === 0 ? (
            <p className="text-sm text-muted">{t("pd_empty_dx")}</p>
          ) : (
            <ul className="space-y-3">
              {diagnoses.map((d) => (
                <li key={d.id} className="border-b border-border last:border-0 pb-3">
                  <p className="font-medium">{d.title || "Diagnosis"}</p>
                  {d.body && <p className="text-sm text-muted mt-1 whitespace-pre-line">{d.body}</p>}
                  <p className="text-xs text-muted mt-1">{fmtDateTime(d.created_at)}</p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      {tab === "graft" && <GraftHealthWidget patientId={id} />}

      {showAssign && (
        <AssignNeurologistsModal
          patient={patient}
          onClose={() => setShowAssign(false)}
          onAssigned={async () => { setShowAssign(false); await refresh(); }}
        />
      )}

      {tab === "donor" && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <Card padded>
            <h3 className="font-semibold mb-3">{t("pd_donor_status")}</h3>
            <Badge tone={DONOR_STATUS_TONE[donorStatus] || "muted"}>
              {String(donorStatus).replace(/_/g, " ")}
            </Badge>
            {donorAlert && (
              <p className="text-sm mt-3 text-[var(--color-success)]">{t("pd_pre_reg_alert")}</p>
            )}
            {patient.organs_pledged?.length > 0 && (
              <p className="text-sm text-muted mt-2">
                {t("pd_pre_reg_organs")}: {patient.organs_pledged.join(", ")}
              </p>
            )}
          </Card>
          <Card padded>
            <div className="flex items-center justify-between mb-3">
              <h3 className="font-semibold">{t("pd_brain_death")}</h3>
              <div className="flex gap-2">
                {!patient.brain_death_assessment_locked &&
                 (user?.role === "DOCTOR" || user?.role === "HOSPITAL_COORDINATOR") && (
                  <Button size="sm" variant="secondary" onClick={() => setShowAssign(true)}>
                    {t("bd_initiate_btn")}
                  </Button>
                )}
                <Button size="sm" to={`/app/brain-death/${patient.id}`}>
                  {brainDeath ? t("pd_open_bd") : t("pd_start_bd")}
                </Button>
              </div>
            </div>
            {patient.brain_death_assessment_locked && (
              <p className="text-xs text-[var(--teal)] mb-2">
                {t("bd_locked_banner")} ({patient.assigned_neurologist_1_name} · {patient.assigned_neurologist_2_name})
              </p>
            )}
            {!brainDeath ? (
              <p className="text-sm text-muted">{t("pd_no_bd")}</p>
            ) : (
              <ul className="text-sm space-y-1">
                <li>GCS: <b>{brainDeath.gcs_score ?? "—"}</b></li>
                <li>Apnea: <b>{brainDeath.apnea_test_result}</b></li>
                <li>Neuro #1: {brainDeath.neurologist_1_name || "—"} {brainDeath.confirmed_at_1 ? `(${fmtDateTime(brainDeath.confirmed_at_1)})` : ""}</li>
                <li>Neuro #2: {brainDeath.neurologist_2_name || "—"} {brainDeath.confirmed_at_2 ? `(${fmtDateTime(brainDeath.confirmed_at_2)})` : ""}</li>
                <li>Declaration: {brainDeath.time_of_declaration ? fmtDateTime(brainDeath.time_of_declaration) : "—"}</li>
                <li className="pt-2">
                  <Badge tone={brainDeath.is_complete ? "success" : "warning"}>
                    {brainDeath.is_complete ? t("pd_bd_complete") : t("pd_bd_pending")}
                  </Badge>
                </li>
              </ul>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}

function AssignNeurologistsModal({ patient, onClose, onAssigned }) {
  const { t } = useT();
  const [neurologists, setNeurologists] = useState([]);
  const [n1, setN1] = useState("");
  const [n2, setN2] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // The /accounts/users/ endpoint is MoH-only; fall back to a small public
    // hospital-scoped neurologist list. In practice the seed pre-creates two
    // neurologists at KHMC, so the doctor seeded there will see both.
    api.get("/accounts/neurologists/")
      .then((r) => setNeurologists(r.data || []))
      .catch(() => setNeurologists([]))
      .finally(() => setLoading(false));
  }, []);

  async function submit() {
    setErr("");
    if (!n1 || !n2 || n1 === n2) {
      setErr("Please pick two different neurologists.");
      return;
    }
    setBusy(true);
    try {
      await api.post("/coordination/brain-death/assign-neurologists/", {
        patient_id: patient.id,
        neurologist_1_id: Number(n1),
        neurologist_2_id: Number(n2),
      });
      await onAssigned();
    } catch (e) {
      setErr(e?.response?.data?.detail || "Failed to assign neurologists.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4" onClick={onClose}>
      <Card className="w-full max-w-lg" onClick={(e) => e.stopPropagation()}>
        <h3 className="display text-lg font-semibold mb-1">{t("bd_initiate_title")}</h3>
        <p className="text-xs text-muted mb-4">{t("bd_assign_help")}</p>
        {loading ? (
          <LoadingBlock />
        ) : neurologists.length === 0 ? (
          <p className="text-sm text-[var(--color-warning)]">{t("bd_no_neurologists")}</p>
        ) : (
          <div className="grid gap-3">
            <div>
              <label>{t("bd_assign_n1")}</label>
              <select value={n1} onChange={(e) => setN1(e.target.value)}>
                <option value="">— {t("bd_assign_pick")} —</option>
                {neurologists.map((u) => (
                  <option key={u.id} value={u.id} disabled={String(u.id) === String(n2)}>
                    {u.full_name} · {u.email}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label>{t("bd_assign_n2")}</label>
              <select value={n2} onChange={(e) => setN2(e.target.value)}>
                <option value="">— {t("bd_assign_pick")} —</option>
                {neurologists.map((u) => (
                  <option key={u.id} value={u.id} disabled={String(u.id) === String(n1)}>
                    {u.full_name} · {u.email}
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}
        {err && <p className="text-sm text-[var(--color-danger)] mt-3">{err}</p>}
        <div className="flex justify-end gap-2 mt-5">
          <Button variant="ghost" onClick={onClose}>{t("cancel")}</Button>
          <Button onClick={submit} disabled={busy || neurologists.length === 0}>
            {busy ? t("loading") : t("bd_assign_submit")}
          </Button>
        </div>
      </Card>
    </div>
  );
}

function GraftHealthWidget({ patientId }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [noProfile, setNoProfile] = useState(false);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setNoProfile(false);
    api.get(`/patients/${patientId}/graft-health/`)
      .then((r) => { if (active) setData(r.data); })
      .catch((e) => {
        if (!active) return;
        if (e?.response?.status === 404) setNoProfile(true);
        else setData(null);
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [patientId]);

  if (loading) return <Card padded><LoadingBlock /></Card>;
  if (noProfile) {
    return (
      <Card padded>
        <p className="text-sm text-muted">
          This patient has no transplant record. Graft-health monitoring is
          available for kidney and liver transplant recipients.
        </p>
      </Card>
    );
  }
  if (!data) {
    return <Card padded><p className="text-sm text-muted">Could not load graft-health data.</p></Card>;
  }

  const tone = GRAFT_TONE[data.status] || "muted";
  const ring = {
    success: "var(--color-success)",
    info: "var(--color-primary)",
    warning: "var(--color-warning)",
    danger: "var(--color-danger)",
    muted: "var(--color-text-muted)",
  }[tone];

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
      <Card padded className="lg:col-span-1">
        <p className="text-xs uppercase tracking-wider text-muted mb-3">
          {String(data.organ)} graft health
        </p>
        <div className="flex items-center gap-4">
          <div
            className="flex h-24 w-24 shrink-0 items-center justify-center rounded-full border-4"
            style={{ borderColor: ring }}
          >
            <span className="text-3xl font-bold">{data.score}</span>
          </div>
          <div>
            <Badge tone={tone}>{data.label}</Badge>
            <p className="text-xs text-muted mt-2">
              Transplanted {data.transplant_date || "—"}
              {data.years_since_transplant != null && (
                <> · {data.years_since_transplant} yr ago</>
              )}
            </p>
            <p className="text-xs text-muted mt-0.5">
              Donor: {data.donor_source || "—"} · Rejection episodes:{" "}
              {data.rejection_episodes ?? 0}
            </p>
          </div>
        </div>
        {!data.has_recent_labs && (
          <p className="text-xs text-[var(--color-warning)] mt-4">
            No recent labs on file — score may be out of date.
          </p>
        )}
      </Card>

      <Card padded className="lg:col-span-2">
        <h3 className="font-semibold mb-3">Contributing factors</h3>
        {(!data.factors || data.factors.length === 0) ? (
          <p className="text-sm text-muted">No factors recorded.</p>
        ) : (
          <ul className="space-y-2">
            {data.factors.map((f, i) => (
              <li
                key={i}
                className="flex items-center justify-between gap-3 border-b border-border last:border-0 pb-2"
              >
                <div className="min-w-0">
                  <p className="text-sm font-medium">{f.label}</p>
                  {f.detail && <p className="text-xs text-muted">{f.detail}</p>}
                </div>
                <Badge tone={f.impact < 0 ? (f.impact <= -20 ? "danger" : "warning") : "success"}>
                  {f.impact > 0 ? `+${f.impact}` : f.impact}
                </Badge>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function DocList({ docs, emptyKey }) {
  const { t } = useT();
  if (docs.length === 0) return <Card padded><p className="text-sm text-muted">{t(emptyKey)}</p></Card>;
  return (
    <Card padded>
      <ul className="space-y-2">
        {docs.map((d) => (
          <li key={d.id} className="flex items-center justify-between border-b border-border last:border-0 pb-2">
            <div className="min-w-0">
              <p className="text-sm font-medium truncate">
                {d.original_filename || d.filename || `Document #${d.id}`}
              </p>
              <p className="text-xs text-muted">
                {(d.kind || d.document_type || "—")} · {fmtDate(d.uploaded_at || d.created_at)}
              </p>
            </div>
            <Badge tone="muted">{d.status || "—"}</Badge>
          </li>
        ))}
      </ul>
    </Card>
  );
}

// ── Clinical Notes Panel ──────────────────────────────────────────────────────

const NOTE_KIND_LABELS = {
  general:        "General",
  progress:       "Progress Note",
  procedure:      "Procedure",
  critical_alert: "Critical Alert",
  followup:       "Follow-up",
};

const WRITER_ROLES = new Set([
  "DOCTOR", "NURSE", "RADIOLOGIST", "NEUROLOGIST", "HOSPITAL_COORDINATOR", "MOH",
]);

function ClinicalNotesPanel({ patientId, user }) {
  const [notes, setNotes]   = useState([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError]   = useState("");
  const [form, setForm]     = useState({ kind: "general", body: "", is_critical: false });
  const [showForm, setShowForm] = useState(false);
  // The body length limit is owned by the backend; we fetch it at runtime and
  // fall back to a sensible default only until that fetch resolves.
  const [maxLength, setMaxLength] = useState(CLINICAL_NOTE_BODY_MAX_LENGTH_FALLBACK);

  const load = useCallback(() => {
    setLoading(true);
    api.get(`/patients/${patientId}/notes/`)
      .then(r => setNotes(r.data))
      .catch(() => setError("Failed to load notes."))
      .finally(() => setLoading(false));
  }, [patientId]);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    let active = true;
    fetchClientConfig()
      .then((cfg) => {
        const v = cfg?.clinical_note_body_max_length;
        if (active && typeof v === "number" && v > 0) setMaxLength(v);
      })
      .catch(() => { /* keep the fallback */ });
    return () => { active = false; };
  }, []);

  const bodyLength = form.body.length;
  const overLimit = bodyLength > maxLength;

  async function submit(e) {
    e.preventDefault();
    if (!form.body.trim() || overLimit) return;
    setSubmitting(true);
    setError("");
    try {
      await api.post(`/patients/${patientId}/notes/`, form);
      setForm({ kind: "general", body: "", is_critical: false });
      setShowForm(false);
      load();
    } catch (ex) {
      setError(ex?.response?.data?.detail ?? "Failed to save note.");
    } finally {
      setSubmitting(false);
    }
  }

  const canWrite = user && WRITER_ROLES.has(user.role);

  function fmtTs(ts) {
    if (!ts) return "—";
    return new Date(ts).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
  }

  return (
    <Card padded>
      <div className="flex items-center justify-between mb-4">
        <h3 className="font-semibold">Clinical Notes</h3>
        {canWrite && !showForm && (
          <button onClick={() => setShowForm(true)}
            className="rounded-xl px-4 py-2 text-sm font-medium
              bg-[var(--color-primary)] text-[var(--color-primary-fg)] hover:opacity-90 transition">
            + Add Note
          </button>
        )}
      </div>

      {/* New note form */}
      {showForm && canWrite && (
        <form onSubmit={submit} className="mb-6 rounded-2xl border border-border bg-elevated p-5 space-y-3">
          <div className="flex flex-wrap gap-3">
            <select
              className="text-sm rounded-xl border border-border bg-surface px-3 py-2"
              value={form.kind}
              onChange={e => setForm(f => ({ ...f, kind: e.target.value }))}
            >
              {Object.entries(NOTE_KIND_LABELS).map(([k, v]) => (
                <option key={k} value={k}>{v}</option>
              ))}
            </select>
            <label className="flex items-center gap-2 text-sm cursor-pointer">
              <input
                type="checkbox"
                className="!w-4 !h-4 !p-0 !m-0 accent-[var(--color-danger)]"
                checked={form.is_critical}
                onChange={e => setForm(f => ({ ...f, is_critical: e.target.checked }))}
              />
              <span className="text-[var(--color-danger)] font-medium">Mark as Critical</span>
            </label>
          </div>
          <textarea
            className={`w-full min-h-[100px] rounded-xl border bg-surface px-3 py-2 text-sm ${
              overLimit ? "border-[var(--color-danger)]" : "border-border"
            }`}
            placeholder="Write clinical note here…"
            value={form.body}
            onChange={e => setForm(f => ({ ...f, body: e.target.value }))}
            required
          />
          <div className="flex items-center justify-between text-xs">
            {overLimit ? (
              <span className="text-[var(--color-danger)]">
                Note is too long — remove {(bodyLength - maxLength).toLocaleString("en-US")} character(s).
              </span>
            ) : (
              <span />
            )}
            <span className={overLimit ? "text-[var(--color-danger)] font-medium" : "text-muted"}>
              {bodyLength.toLocaleString("en-US")} / {maxLength.toLocaleString("en-US")}
            </span>
          </div>
          {error && <p className="text-sm text-[var(--color-danger)]">{error}</p>}
          <div className="flex gap-2">
            <button type="submit" disabled={submitting || overLimit}
              className="rounded-xl px-5 py-2 text-sm font-semibold disabled:opacity-50 disabled:cursor-not-allowed
                bg-[var(--color-primary)] text-[var(--color-primary-fg)] hover:opacity-90 transition">
              {submitting ? "Saving…" : "Save Note"}
            </button>
            <button type="button" onClick={() => setShowForm(false)}
              className="rounded-xl px-5 py-2 text-sm border border-border hover:bg-bg transition">
              Cancel
            </button>
          </div>
        </form>
      )}

      {/* Notes list */}
      {loading ? (
        <p className="text-sm text-muted text-center py-8">Loading notes…</p>
      ) : notes.length === 0 ? (
        <p className="text-sm text-muted text-center py-8">No clinical notes on file.</p>
      ) : (
        <div className="space-y-3">
          {notes.map(note => (
            <div key={note.id}
              className={`rounded-2xl border p-4 ${
                note.is_critical
                  ? "border-[color-mix(in_oklch,var(--color-danger)_35%,transparent)] bg-[color-mix(in_oklch,var(--color-danger)_8%,var(--color-surface))]"
                  : "border-border bg-surface"
              }`}>
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-2 flex-wrap">
                  {note.is_critical && (
                    <span className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[0.65rem]
                      font-semibold bg-[color-mix(in_oklch,var(--color-danger)_18%,var(--color-surface))]
                      text-[var(--color-danger)] border border-[color-mix(in_oklch,var(--color-danger)_30%,transparent)]">
                      <span className="w-1.5 h-1.5 rounded-full bg-[var(--color-danger)] animate-pulse" />
                      CRITICAL
                    </span>
                  )}
                  <span className="text-xs text-muted border border-border rounded-full px-2 py-0.5">
                    {NOTE_KIND_LABELS[note.kind] ?? note.kind}
                  </span>
                </div>
                <span className="text-[0.65rem] text-muted mono whitespace-nowrap shrink-0">
                  {fmtTs(note.created_at)}
                </span>
              </div>
              <p className="mt-2 text-sm leading-relaxed">{note.body}</p>
              <p className="mt-2 text-[0.65rem] text-muted">
                By {note.author_name ?? "Unknown"} · {note.author_role ?? ""}
              </p>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

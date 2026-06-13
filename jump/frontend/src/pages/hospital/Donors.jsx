import { useEffect, useMemo, useState } from "react";
import { api } from "../../lib/api";
import { Card, Badge, PageHeader, Button, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtDateTime, redactNationalId } from "../../lib/format";

const TONE = {
  pending: "warning",
  consented: "success",
  unavailable: "danger",
};

const KIND = { deceased: "Deceased", living: "Living", pre_registered: "Pre-Registered" };

const STATUS_TONE = {
  pending: "warning",
  approved: "success",
  rejected: "danger",
};

const MOH_REVIEW_TONE = {
  awaiting_moh: "warning",
  moh_approved: "success",
  moh_rejected: "danger",
};

const ORGAN_OPTIONS = [
  { value: "kidney", label: "Kidney" },
  { value: "liver_partial", label: "Liver (partial)" },
];

const initialForm = {
  patient: "",
  recipient_name: "",
  recipient_relationship: "",
  organ_offered: "kidney",
  notes: "",
};

export default function Donors() {
  const { t } = useT();
  const [view, setView] = useState("all");
  const [donors, setDonors] = useState([]);
  const [profiles, setProfiles] = useState([]);
  const [patients, setPatients] = useState([]);
  const [loading, setLoading] = useState(true);

  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState(initialForm);
  const [saving, setSaving] = useState(false);
  const [errors, setErrors] = useState({});
  const [serverError, setServerError] = useState("");

  const load = async () => {
    setLoading(true);
    try {
      const [dn, pr, pa] = await Promise.all([
        api.get("/coordination/donors/"),
        api.get("/coordination/living-donor-profiles/"),
        api.get("/patients/"),
      ]);
      setDonors(dn.data);
      setProfiles(pr.data);
      setPatients(pa.data);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  const update = (k, v) => {
    setForm((f) => ({ ...f, [k]: v }));
    setErrors((e) => ({ ...e, [k]: null }));
  };

  const validate = () => {
    const e = {};
    if (!form.patient) e.patient = "Required.";
    if (!form.recipient_name.trim()) e.recipient_name = "Required.";
    if (!form.recipient_relationship.trim()) e.recipient_relationship = "Required.";
    if (!form.organ_offered) e.organ_offered = "Required.";
    setErrors(e);
    return Object.keys(e).length === 0;
  };

  const submit = async (ev) => {
    ev.preventDefault();
    setServerError("");
    if (!validate()) return;
    setSaving(true);
    try {
      await api.post("/coordination/living-donor-profiles/", {
        patient: Number(form.patient),
        recipient_name: form.recipient_name.trim(),
        recipient_relationship: form.recipient_relationship.trim(),
        organ_offered: form.organ_offered,
        notes: form.notes.trim(),
      });
      setForm(initialForm);
      setShowForm(false);
      await load();
    } catch (err) {
      const data = err?.response?.data;
      if (data && typeof data === "object") {
        setErrors(data);
        setServerError(data.detail || "");
      } else {
        setServerError(String(err));
      }
    } finally {
      setSaving(false);
    }
  };

  const sortedProfiles = useMemo(
    () => [...profiles].sort((a, b) => (b.created_at || "").localeCompare(a.created_at || "")),
    [profiles]
  );

  return (
    <div>
      <PageHeader
        title={t("nav_donors")}
        subtitle={`${donors.length} donor records · ${profiles.length} living-donor profiles`}
        right={
          view === "all" ? (
            <Button to="/app/donors/new"><Icon.Plus /> {t("donor_register")}</Button>
          ) : (
            <Button onClick={() => setShowForm((s) => !s)}>
              <Icon.Plus /> {t("living_donors_register")}
            </Button>
          )
        }
      />

      <div className="flex flex-wrap gap-2 mb-4">
        {[
          { key: "all", label: t("nav_donors") },
          { key: "living", label: t("nav_living_donors") },
        ].map((tb) => (
          <button
            key={tb.key}
            onClick={() => { setView(tb.key); setShowForm(false); }}
            className={`rounded-full border px-4 py-2 text-sm transition ${view === tb.key ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]" : "border-border hover:bg-elevated"}`}
          >{tb.label}</button>
        ))}
      </div>

      {view === "all" && (
        loading ? <Card><LoadingBlock /></Card> : (
          <div className="grid md:grid-cols-2 gap-4">
            {donors.map((d) => (
              <Card key={d.id}>
                <div className="flex items-start justify-between">
                  <div>
                    <p className="display text-lg font-semibold">
                      {d.patient?.full_name_en || `Donor #${d.id}`}
                    </p>
                    <p className="text-xs text-muted">{KIND[d.kind] || d.kind} · {d.registering_hospital_name || "—"}</p>
                  </div>
                  <div className="flex flex-col items-end gap-1.5">
                    {d.moh_review_status && (
                      <Badge tone={MOH_REVIEW_TONE[d.moh_review_status] || "muted"}>
                        {(d.moh_review_status_label || d.moh_review_status).replace(/_/g, " ")}
                      </Badge>
                    )}
                    <Badge tone={TONE[d.status] || "muted"}>{d.status}</Badge>
                  </div>
                </div>
                {d.moh_decision_note && (
                  <p className="mt-2 text-xs text-muted italic">MoH note: {d.moh_decision_note}</p>
                )}
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {(d.organs_pledged || []).map((o) => (
                    <span key={o} className="text-[0.65rem] uppercase tracking-widest rounded-full border border-border px-2 py-0.5">{o}</span>
                  ))}
                </div>
                {d.notes && <p className="mt-3 text-sm text-muted">{d.notes}</p>}
                <p className="mt-3 text-[0.7rem] text-muted">Registered {fmtDateTime(d.registered_at)}</p>
              </Card>
            ))}
          </div>
        )
      )}

      {view === "living" && (
        <>
          {showForm && (
            <Card className="mb-4">
              <form onSubmit={submit} className="grid md:grid-cols-2 gap-3">
                <div>
                  <label>Donor (patient on file)</label>
                  <select
                    value={form.patient}
                    onChange={(e) => update("patient", e.target.value)}
                    disabled={patients.length === 0}
                  >
                    <option value="">— Select donor —</option>
                    {patients.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.full_name_en} · {redactNationalId(p.national_id)}
                      </option>
                    ))}
                  </select>
                  {errors.patient && <p className="text-xs text-[var(--color-danger)] mt-1">{errors.patient}</p>}
                </div>
                <div>
                  <label>{t("living_donor_organ")}</label>
                  <select
                    value={form.organ_offered}
                    onChange={(e) => update("organ_offered", e.target.value)}
                  >
                    {ORGAN_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                  </select>
                  {errors.organ_offered && <p className="text-xs text-[var(--color-danger)] mt-1">{errors.organ_offered}</p>}
                </div>
                <div>
                  <label>{t("living_donor_recipient_name")}</label>
                  <input
                    value={form.recipient_name}
                    onChange={(e) => update("recipient_name", e.target.value)}
                  />
                  {errors.recipient_name && <p className="text-xs text-[var(--color-danger)] mt-1">{errors.recipient_name}</p>}
                </div>
                <div>
                  <label>{t("living_donor_recipient_relationship")}</label>
                  <input
                    value={form.recipient_relationship}
                    onChange={(e) => update("recipient_relationship", e.target.value)}
                    placeholder="e.g. Sibling, Spouse, Parent"
                  />
                  {errors.recipient_relationship && <p className="text-xs text-[var(--color-danger)] mt-1">{errors.recipient_relationship}</p>}
                </div>
                <div className="md:col-span-2">
                  <label>{t("living_donor_notes")}</label>
                  <textarea
                    rows={3}
                    value={form.notes}
                    onChange={(e) => update("notes", e.target.value)}
                  />
                </div>
                {serverError && (
                  <p className="md:col-span-2 text-sm text-[var(--color-danger)]">{serverError}</p>
                )}
                <div className="md:col-span-2 flex gap-2">
                  <Button type="submit" disabled={saving}>
                    {saving ? t("loading") : t("living_donors_register")}
                  </Button>
                  <Button variant="ghost" onClick={() => { setShowForm(false); setForm(initialForm); setErrors({}); }}>
                    Cancel
                  </Button>
                </div>
              </form>
            </Card>
          )}

          {loading ? (
            <Card><LoadingBlock /></Card>
          ) : sortedProfiles.length === 0 ? (
            <Card className="text-center">
              <p className="text-muted">{t("living_donors_empty")}</p>
            </Card>
          ) : (
            <div className="grid md:grid-cols-2 gap-4">
              {sortedProfiles.map((p) => (
                <LivingDonorCard key={p.id} profile={p} />
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}

function LivingDonorCard({ profile: p }) {
  const [open, setOpen] = useState(false);
  const [events, setEvents] = useState(null);
  const [loading, setLoading] = useState(false);

  const toggle = async () => {
    const next = !open;
    setOpen(next);
    if (next && events === null) {
      setLoading(true);
      try {
        const { data } = await api.get(`/coordination/living-donor-profiles/${p.id}/timeline/`);
        setEvents(data);
      } catch {
        setEvents([]);
      } finally {
        setLoading(false);
      }
    }
  };

  return (
    <Card>
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="display text-lg font-semibold">
            {p.patient_detail?.full_name_en || `Patient #${p.patient}`}
          </p>
          <p className="text-xs text-muted">
            {p.organ_offered_label} · {p.hospital_name || "—"}
          </p>
        </div>
        <Badge tone={STATUS_TONE[p.status] || "muted"}>{p.status_label || p.status}</Badge>
      </div>
      <div className="mt-3 text-sm space-y-1">
        <p>
          <span className="text-muted">Recipient:</span>{" "}
          <span className="font-medium">{p.recipient_name}</span>
          {p.recipient_relationship && (
            <span className="text-muted"> ({p.recipient_relationship})</span>
          )}
        </p>
        {p.notes && <p className="text-muted">{p.notes}</p>}
      </div>
      <p className="mt-3 text-[0.7rem] text-muted">
        Registered {fmtDateTime(p.created_at)}
        {p.registered_by_name ? ` · by ${p.registered_by_name}` : ""}
      </p>

      <button
        type="button"
        onClick={toggle}
        className="mt-3 text-sm text-[var(--color-primary)] inline-flex items-center gap-1 hover:underline"
      >
        {open ? "Hide timeline" : "View timeline"}
      </button>

      {open && (
        <div className="mt-3 border-t border-border pt-3">
          {loading ? (
            <LoadingBlock />
          ) : (events || []).length === 0 ? (
            <p className="text-xs text-muted">No timeline events recorded.</p>
          ) : (
            <ol className="space-y-2">
              {events.map((ev) => (
                <li key={ev.id} className="flex gap-3 text-sm">
                  <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-[var(--color-primary)]" />
                  <div>
                    <p className="font-medium">{ev.label}</p>
                    <p className="text-xs text-muted">
                      {fmtDateTime(ev.occurred_at)}
                      {ev.actor_name ? ` · ${ev.actor_name}` : ""}
                    </p>
                  </div>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </Card>
  );
}

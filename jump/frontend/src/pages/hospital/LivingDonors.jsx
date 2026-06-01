import { useEffect, useMemo, useState } from "react";
import { api } from "../../lib/api";
import { Card, Badge, PageHeader, Button, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtDateTime, redactNationalId } from "../../lib/format";

const STATUS_TONE = {
  pending: "warning",
  approved: "success",
  rejected: "danger",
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

export default function LivingDonors() {
  const { t } = useT();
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
      const [pr, pa] = await Promise.all([
        api.get("/coordination/living-donor-profiles/"),
        api.get("/patients/"),
      ]);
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
        title={t("living_donors_title")}
        subtitle={`${t("living_donors_sub")} · ${profiles.length} on file`}
        right={
          <Button onClick={() => setShowForm((s) => !s)}>
            <Icon.Plus /> {t("living_donors_register")}
          </Button>
        }
      />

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
            <Card key={p.id}>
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
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

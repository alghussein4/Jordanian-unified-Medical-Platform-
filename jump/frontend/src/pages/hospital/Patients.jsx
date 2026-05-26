import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../../lib/api";
import { Card, BloodPill, Badge, PageHeader, Button, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtDate } from "../../lib/format";
import UrgencyBadge from "../../components/UrgencyBadge";

const ALLOWED = [".pdf", ".jpg", ".jpeg", ".png"];
const ALLOWED_MIME = ["application/pdf", "image/jpeg", "image/jpg", "image/png"];
const MAX_BYTES = 10 * 1024 * 1024;

export default function Patients() {
  const { t } = useT();
  const navigate = useNavigate();
  const [patients, setPatients] = useState([]);
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(true);

  // Import state
  const fileInputRef = useRef(null);
  const [dragOver, setDragOver] = useState(false);
  const [importing, setImporting] = useState(false);
  const [importErr, setImportErr] = useState("");
  const [imported, setImported] = useState(null);  // payload from backend
  const [showReview, setShowReview] = useState(false);
  const [showDup, setShowDup] = useState(false);
  const [creating, setCreating] = useState(false);

  function refresh() {
    setLoading(true);
    api.get("/patients/")
      .then((r) => setPatients(Array.isArray(r.data) ? r.data : r.data.results || []))
      .finally(() => setLoading(false));
  }
  useEffect(refresh, []);

  const filtered = useMemo(() => {
    const term = q.toLowerCase();
    return patients.filter((p) =>
      !term || p.full_name_en.toLowerCase().includes(term) || p.national_id.includes(term) || (p.full_name_ar || "").includes(term)
    );
  }, [patients, q]);

  async function handleFile(file) {
    setImportErr("");
    if (!file) return;
    const name = (file.name || "").toLowerCase();
    const okExt = ALLOWED.some((e) => name.endsWith(e));
    const okMime = !file.type || ALLOWED_MIME.includes(file.type);
    if (!okExt || !okMime) {
      setImportErr(t("import_err_type"));
      return;
    }
    if (file.size > MAX_BYTES) {
      setImportErr(t("import_err_size"));
      return;
    }
    setImporting(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const { data } = await api.post("/records/patient-file/import/", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setImported(data);
      if (data.existing_patient_id || data.existing_at_other_hospital) {
        setShowDup(true);
      } else {
        setShowReview(true);
      }
    } catch (e) {
      setImportErr(e?.response?.data?.detail || t("import_err_generic"));
    } finally {
      setImporting(false);
    }
  }

  function onDrop(e) {
    e.preventDefault();
    setDragOver(false);
    const file = e.dataTransfer.files?.[0];
    handleFile(file);
  }

  async function createFromImport() {
    if (!imported) return;
    setCreating(true);
    try {
      const ext = imported.extracted || {};
      const payload = {
        national_id: ext.national_id,
        full_name_en: ext.full_name_en || "Imported Patient",
        full_name_ar: ext.full_name_en || "مستورد",
        dob: ext.dob || "1980-01-01",
        blood_type: ext.blood_type || "O+",
        sex: "M",
        governorate: "Amman",
      };
      const { data } = await api.post("/patients/", payload);
      setShowReview(false);
      setShowDup(false);
      setImported(null);
      navigate(`/app/patients/${data.id}`);
    } catch (e) {
      setImportErr(e?.response?.data?.detail || JSON.stringify(e?.response?.data || {}));
    } finally {
      setCreating(false);
    }
  }

  return (
    <div>
      <PageHeader
        title={t("nav_patients")}
        subtitle={`${t("patients_subtitle")} · ${patients.length} on file`}
        right={<Button to="/app/patients/new"><Icon.Plus /> {t("patients_new")}</Button>}
      />

      {!loading && patients.length === 0 && (
        <Card className="mb-4 text-center">
          <p className="display text-lg font-semibold">{t("patients_empty_title")}</p>
          <p className="text-sm text-muted mt-1">{t("patients_empty_sub")}</p>
          <div className="mt-4 flex justify-center">
            <Button to="/app/patients/new"><Icon.Plus /> {t("patients_new")}</Button>
          </div>
        </Card>
      )}

      {/* Drag-and-drop import zone */}
      <div
        onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
        onDragLeave={() => setDragOver(false)}
        onDrop={onDrop}
        onClick={() => fileInputRef.current?.click()}
        className={`mb-4 cursor-pointer rounded-2xl border-2 border-dashed p-6 text-center transition
          ${dragOver
            ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_10%,var(--color-surface))]"
            : "border-border bg-surface hover:border-[color-mix(in_oklch,var(--color-primary)_50%,transparent)]"}`}
      >
        <input
          ref={fileInputRef}
          type="file"
          className="hidden"
          accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
          onChange={(e) => handleFile(e.target.files?.[0])}
        />
        {importing ? (
          <p className="text-sm text-muted">{t("import_processing")}</p>
        ) : (
          <>
            <p className="font-semibold">{t("import_drop_title")}</p>
            <p className="text-xs text-muted mt-1">{t("import_drop_sub")} {t("import_or_browse")}</p>
          </>
        )}
        {importErr && <p className="text-sm text-[var(--color-danger)] mt-2">{importErr}</p>}
      </div>

      <Card padded={false}>
        <div className="p-4 border-b border-border">
          <div className="relative">
            <Icon.Search className="absolute left-3 top-3.5 text-muted" />
            <input
              className="!pl-10"
              placeholder={t("patients_search")}
              value={q}
              onChange={(e)=>setQ(e.target.value)}
            />
          </div>
        </div>
        {loading ? (
          <div className="p-6"><LoadingBlock /></div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wider text-muted bg-elevated">
                <tr>
                  <th className="px-4 py-3">Name</th>
                  <th className="px-4 py-3">Urgency</th>
                  <th className="px-4 py-3">National ID</th>
                  <th className="px-4 py-3">Blood</th>
                  <th className="px-4 py-3">Sex</th>
                  <th className="px-4 py-3">DOB</th>
                  <th className="px-4 py-3">Governorate</th>
                  <th className="px-4 py-3 text-right">History</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((p) => (
                  <tr
                    key={p.id}
                    role="link"
                    tabIndex={0}
                    onClick={() => navigate(`/app/patients/${p.id}`)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        navigate(`/app/patients/${p.id}`);
                      }
                    }}
                    className="border-t border-border hover:bg-elevated/40 cursor-pointer focus:outline-none focus:ring-2 focus:ring-[var(--color-primary)]"
                  >
                    <td className="px-4 py-3">
                      <Link to={`/app/patients/${p.id}`} className="block" onClick={(e)=>e.stopPropagation()}>
                        <p className="font-medium hover:underline">{p.full_name_en}</p>
                        <p className="text-xs text-muted ar">{p.full_name_ar}</p>
                      </Link>
                    </td>
                    <td className="px-4 py-3">
                      <UrgencyBadge urgency={p.urgency} />
                    </td>
                    <td className="px-4 py-3 mono text-xs">{p.national_id}</td>
                    <td className="px-4 py-3"><BloodPill type={p.blood_type} /></td>
                    <td className="px-4 py-3">{p.sex}</td>
                    <td className="px-4 py-3">{fmtDate(p.dob)}</td>
                    <td className="px-4 py-3">{p.governorate}</td>
                    <td className="px-4 py-3 text-right">
                      <Badge tone="muted">{p.history_count}</Badge>
                    </td>
                  </tr>
                ))}
                {filtered.length === 0 && (
                  <tr><td colSpan={7} className="px-4 py-8 text-center text-muted">No matches.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Duplicate-NID modal */}
      {showDup && imported && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4" onClick={() => setShowDup(false)}>
          <Card className="w-full max-w-lg" onClick={(e) => e.stopPropagation()}>
            <h3 className="display text-lg font-semibold mb-1">{t("import_existing_title")}</h3>
            <p className="text-xs text-muted mb-4">
              {imported.existing_at_other_hospital
                ? "A patient with this National ID is already registered at another hospital. Contact the Ministry of Health to request a transfer."
                : t("import_existing_sub")}
            </p>
            <div className="rounded-xl border border-border bg-bg p-3 text-sm">
              <p><span className="text-muted">National ID:</span> <span className="mono">{imported.extracted?.national_id}</span></p>
              <p><span className="text-muted">Name:</span> {imported.extracted?.full_name_en}</p>
            </div>
            <div className="flex justify-end gap-2 mt-5">
              <Button variant="ghost" onClick={() => { setShowDup(false); setImported(null); }}>
                {imported.existing_at_other_hospital ? "Close" : t("cancel")}
              </Button>
              {imported.existing_patient_id && (
                <Button onClick={() => navigate(`/app/patients/${imported.existing_patient_id}`)}>
                  {t("import_open_existing")}
                </Button>
              )}
            </div>
          </Card>
        </div>
      )}

      {/* Review modal */}
      {showReview && imported && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4" onClick={() => setShowReview(false)}>
          <Card className="w-full max-w-2xl" onClick={(e) => e.stopPropagation()}>
            <h3 className="display text-lg font-semibold mb-3">{t("import_review_title")}</h3>
            <div className="grid sm:grid-cols-2 gap-3 text-sm">
              <Field k="National ID" v={imported.extracted?.national_id} mono />
              <Field k="Full name" v={imported.extracted?.full_name_en} />
              <Field k="Date of birth" v={imported.extracted?.dob} />
              <Field k="Blood type" v={imported.extracted?.blood_type} />
              <Field k="Primary diagnosis" v={imported.extracted?.primary_diagnosis} wide />
            </div>
            {imported.is_pre_registered_donor && (
              <div className="mt-3 rounded-xl border border-[color-mix(in_oklch,var(--color-success)_30%,transparent)] bg-[color-mix(in_oklch,var(--color-success)_8%,var(--color-surface))] p-3 text-sm">
                <p className="font-semibold text-[var(--color-success)]">Pre-registered organ donor</p>
                <p className="text-xs text-muted mt-1">Organs pledged: {(imported.organs_pledged || []).join(", ") || "—"}</p>
              </div>
            )}
            {imported.medical_alerts?.length > 0 && (
              <div className="mt-3">
                <p className="text-sm font-semibold mb-2">{t("import_alerts")}</p>
                <ul className="space-y-1">
                  {imported.medical_alerts.map((a, i) => (
                    <li key={i} className="text-sm rounded-lg border border-[color-mix(in_oklch,var(--color-warning)_30%,transparent)] bg-[color-mix(in_oklch,var(--color-warning)_8%,var(--color-surface))] px-3 py-2">
                      <Badge tone={a.severity === "high" ? "danger" : "warning"} className="mr-2">{a.severity}</Badge>
                      {a.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {importErr && <p className="text-sm text-[var(--color-danger)] mt-3">{importErr}</p>}
            <div className="flex justify-end gap-2 mt-5">
              <Button variant="ghost" onClick={() => { setShowReview(false); setImported(null); }}>{t("cancel")}</Button>
              <Button onClick={createFromImport} disabled={creating}>
                {creating ? t("loading") : t("import_confirm_create")}
              </Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

function Field({ k, v, mono, wide }) {
  return (
    <div className={wide ? "sm:col-span-2" : ""}>
      <p className="text-xs text-muted">{k}</p>
      <p className={mono ? "mono" : ""}>{v || "—"}</p>
    </div>
  );
}

import { useEffect, useRef, useState } from "react";
import { api } from "../../lib/api";
import { Card, Button, Badge, PageHeader, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtPct, redactNationalId } from "../../lib/format";

const GOVERNORATES = [
  "Amman", "Irbid", "Zarqa", "Balqa", "Madaba", "Karak",
  "Tafilah", "Maan", "Aqaba", "Mafraq", "Jerash", "Ajloun",
];
const BLOOD_TYPES = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"];

export default function Records() {
  const { t } = useT();
  const [patients, setPatients] = useState([]);
  const [patientId, setPatientId] = useState("");
  const [query, setQuery] = useState("");
  const [focused, setFocused] = useState(false);
  const [kind, setKind] = useState("lab_report");
  const [file, setFile] = useState(null);
  const [fileError, setFileError] = useState("");
  const [doc, setDoc] = useState(null);
  const [busy, setBusy] = useState(false);
  const [uploadError, setUploadError] = useState("");

  // New-patient ("create folder") flow.
  const [showCreate, setShowCreate] = useState(false);
  const [newP, setNewP] = useState({ national_id: "", dob: "", blood_type: "", sex: "", governorate: "" });
  const [createErr, setCreateErr] = useState("");
  const [creating, setCreating] = useState(false);
  const [createBanner, setCreateBanner] = useState("");

  const boxRef = useRef(null);

  useEffect(() => {
    api.get("/patients/").then((r) => setPatients(r.data));
  }, []);

  useEffect(() => {
    function onDocClick(e) {
      if (boxRef.current && !boxRef.current.contains(e.target)) setFocused(false);
    }
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  const q = query.trim().toLowerCase();
  const matches = q
    ? patients.filter(
        (p) =>
          (p.full_name_en || "").toLowerCase().includes(q) ||
          (p.national_id || "").includes(query.trim()),
      )
    : patients;
  const noMatch = q.length > 0 && matches.length === 0;

  function selectPatient(p) {
    setPatientId(p.id);
    setQuery(p.full_name_en);
    setFocused(false);
    setShowCreate(false);
    setCreateErr("");
    setCreateBanner("");
  }

  function onQueryChange(e) {
    setQuery(e.target.value);
    setPatientId("");
    setShowCreate(false);
    setCreateErr("");
    setCreateBanner("");
    setFocused(true);
  }

  function beginCreate() {
    setShowCreate(true);
    setFocused(false);
    setCreateErr("");
  }

  async function createFolder(e) {
    e.preventDefault();
    setCreateErr("");
    const name = query.trim();
    if (!name) { setCreateErr("Please enter the patient's full name."); return; }
    if (!/^\d{10}$/.test(newP.national_id)) { setCreateErr("National ID must be exactly 10 digits."); return; }
    if (!newP.dob) { setCreateErr("Date of birth is required."); return; }
    if (!newP.blood_type) { setCreateErr("Blood type is required."); return; }
    if (!newP.sex) { setCreateErr("Sex is required."); return; }
    if (!newP.governorate) { setCreateErr("Governorate is required."); return; }
    setCreating(true);
    try {
      const { data } = await api.post("/patients/", {
        full_name_en: name,
        national_id: newP.national_id,
        dob: newP.dob,
        blood_type: newP.blood_type,
        sex: newP.sex,
        governorate: newP.governorate,
      });
      setPatients((prev) => [data, ...prev]);
      setPatientId(data.id);
      setQuery(data.full_name_en);
      setShowCreate(false);
      setNewP({ national_id: "", dob: "", blood_type: "", sex: "", governorate: "" });
      setCreateBanner(`Patient file is being created for ${data.full_name_en}.`);
    } catch (err) {
      const d = err?.response?.data;
      let msg = "Could not create the patient folder. Please check the details and try again.";
      if (d) {
        if (typeof d === "string") msg = d;
        else if (d.detail) msg = d.detail;
        else {
          const first = Object.values(d)[0];
          if (Array.isArray(first)) msg = first[0];
          else if (typeof first === "string") msg = first;
        }
      }
      setCreateErr(msg);
    } finally {
      setCreating(false);
    }
  }

  function onFileChange(e) {
    const f = e.target.files?.[0] || null;
    setFileError("");
    if (f && f.type !== "application/pdf") {
      setFile(null);
      setFileError("Only PDF documents are accepted.");
      return;
    }
    setFile(f);
  }

  async function upload(e) {
    e.preventDefault();
    setUploadError("");
    if (!patientId) { setUploadError("Please select or create a patient first."); return; }
    if (!file) { setFileError("Please choose a file to upload."); return; }
    if (file.type !== "application/pdf") { setFileError("Only PDF documents are accepted."); return; }
    setBusy(true);
    setDoc(null);
    try {
      const fd = new FormData();
      fd.append("patient", patientId);
      fd.append("kind", kind);
      fd.append("file", file);
      const { data } = await api.post("/records/documents/", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setDoc(data);
    } catch (err) {
      const data = err?.response?.data;
      setUploadError(
        (data && (data.detail || data.error)) ||
        (err?.response?.status === 415 ? "Only PDF documents are accepted." : "Upload failed. Please try again.")
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <PageHeader title={t("nav_records")} subtitle="Upload prescriptions, lab reports, and radiology notes. Reading runs on-device — no patient data leaves the server." />
      <div className="grid lg:grid-cols-2 gap-4">
        <Card>
          <h2 className="display text-lg font-semibold mb-4">{t("records_upload")}</h2>
          <form onSubmit={upload} className="space-y-3">
            <div ref={boxRef} className="relative">
              <label>Patient name</label>
              <input
                type="text"
                value={query}
                placeholder="Start typing a patient's name…"
                autoComplete="off"
                onChange={onQueryChange}
                onFocus={() => setFocused(true)}
              />
              {patientId && (
                <p className="text-xs mt-1 text-[var(--color-success)] flex items-center gap-1">
                  <Icon.Check /> Selected existing patient file
                </p>
              )}
              {focused && matches.length > 0 && !patientId && (
                <ul className="absolute z-20 mt-1 w-full max-h-56 overflow-auto rounded-xl border border-border bg-[var(--color-surface)] shadow-lg">
                  {matches.slice(0, 8).map((p) => (
                    <li key={p.id}>
                      <button
                        type="button"
                        onClick={() => selectPatient(p)}
                        className="w-full text-left px-3 py-2 hover:bg-[color-mix(in_oklch,var(--color-accent)_12%,transparent)]"
                      >
                        <span className="font-medium">{p.full_name_en}</span>
                        <span className="text-xs text-muted"> · {redactNationalId(p.national_id)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {noMatch && !showCreate && !patientId && (
              <div className="rounded-xl border border-[color-mix(in_oklch,var(--color-accent)_30%,transparent)] bg-[color-mix(in_oklch,var(--color-accent)_8%,var(--color-surface))] p-3 text-sm">
                <p className="mb-2">No patient matches “{query.trim()}”. Create a folder for this patient?</p>
                <Button type="button" variant="secondary" onClick={beginCreate}>
                  <Icon.Plus /> Create folder
                </Button>
              </div>
            )}

            {showCreate && (
              <div className="rounded-xl border border-border bg-[color-mix(in_oklch,var(--color-accent)_5%,var(--color-surface))] p-3 space-y-2">
                <p className="text-sm font-medium">New patient: {query.trim()}</p>
                <div className="grid grid-cols-2 gap-2">
                  <div className="col-span-2">
                    <label>National ID</label>
                    <input
                      type="text" inputMode="numeric" maxLength={10}
                      value={newP.national_id}
                      onChange={(e) => setNewP({ ...newP, national_id: e.target.value.replace(/\D/g, "") })}
                      placeholder="10 digits"
                    />
                  </div>
                  <div>
                    <label>Date of birth</label>
                    <input type="date" value={newP.dob} onChange={(e) => setNewP({ ...newP, dob: e.target.value })} />
                  </div>
                  <div>
                    <label>Blood type</label>
                    <select value={newP.blood_type} onChange={(e) => setNewP({ ...newP, blood_type: e.target.value })}>
                      <option value="">—</option>
                      {BLOOD_TYPES.map((b) => <option key={b} value={b}>{b}</option>)}
                    </select>
                  </div>
                  <div>
                    <label>Sex</label>
                    <select value={newP.sex} onChange={(e) => setNewP({ ...newP, sex: e.target.value })}>
                      <option value="">—</option>
                      <option value="M">Male</option>
                      <option value="F">Female</option>
                    </select>
                  </div>
                  <div>
                    <label>Governorate</label>
                    <select value={newP.governorate} onChange={(e) => setNewP({ ...newP, governorate: e.target.value })}>
                      <option value="">—</option>
                      {GOVERNORATES.map((g) => <option key={g} value={g}>{g}</option>)}
                    </select>
                  </div>
                </div>
                {createErr && <p className="text-xs text-[var(--color-danger)]">{createErr}</p>}
                <div className="flex gap-2">
                  <Button type="button" onClick={createFolder} disabled={creating}>
                    {creating ? "Creating…" : "Create patient folder"}
                  </Button>
                  <Button type="button" variant="ghost" onClick={() => setShowCreate(false)}>Cancel</Button>
                </div>
              </div>
            )}

            {createBanner && (
              <div className="rounded-xl border border-[color-mix(in_oklch,var(--color-success)_30%,transparent)] bg-[color-mix(in_oklch,var(--color-success)_8%,var(--color-surface))] p-3 text-sm flex items-center gap-2">
                <Icon.Check /> {createBanner} You can now upload documents to it.
              </div>
            )}

            <div>
              <label>Document</label>
              <select value={kind} onChange={(e) => setKind(e.target.value)}>
                <option value="lab_report">Lab report</option>
                <option value="prescription">Prescription</option>
                <option value="radiology_report">Radiology report</option>
              </select>
            </div>
            <div>
              <label>{t("records_choose_file")}</label>
              <input type="file" accept="application/pdf" onChange={onFileChange} />
              <p className="text-xs text-muted mt-1">
                PDF documents only. Text is read on-device and structured fields are extracted automatically.
              </p>
              {fileError && <p className="text-xs text-[var(--color-danger)] mt-1">{fileError}</p>}
            </div>
            {uploadError && (
              <div className="rounded-xl border border-[color-mix(in_oklch,var(--color-danger)_30%,transparent)] bg-[color-mix(in_oklch,var(--color-danger)_8%,var(--color-surface))] p-3 text-sm text-[var(--color-danger)]">
                {uploadError}
              </div>
            )}
            <Button type="submit" disabled={busy || !patientId}>
              {busy ? t("records_processing") : "Upload & process"}
            </Button>
          </form>
        </Card>

        <Card>
          <h2 className="display text-lg font-semibold mb-4">{t("records_extracted")}</h2>
          {!doc && !busy && <p className="text-sm text-muted">Upload a document to see extracted fields here.</p>}
          {busy && <LoadingBlock label={t("records_processing")} />}
          {doc && (
            <>
              <div className="flex items-center gap-2 mb-3">
                <Badge tone="success"><Icon.Check /> processed</Badge>
                <span className="text-xs text-muted">Document #{doc.id} · {doc.kind}</span>
              </div>
              {doc.extracted_fields.length === 0 ? (
                <div className="rounded-xl border border-[color-mix(in_oklch,var(--color-warning)_30%,transparent)] bg-[color-mix(in_oklch,var(--color-warning)_8%,var(--color-surface))] p-3 text-sm">
                  No fields could be read from this document. Please make sure the file is a legible PDF and re-upload.
                </div>
              ) : (
                <>
                  {doc.has_unclear_fields && (
                    <div className="mb-3 rounded-xl border border-[color-mix(in_oklch,var(--color-warning)_30%,transparent)] bg-[color-mix(in_oklch,var(--color-warning)_8%,var(--color-surface))] p-3 text-sm">
                      Some fields were extracted with low confidence. Please verify the flagged values before relying on them.
                    </div>
                  )}
                  <ul className="divide-y divide-border">
                    {doc.extracted_fields.map((f) => (
                      <li key={f.id} className="py-2 flex items-center justify-between gap-3">
                        <div>
                          <p className="text-xs uppercase text-muted tracking-wider">{f.field_key}</p>
                          <p className="font-medium mono">{f.field_value}</p>
                        </div>
                        {f.confidence < 0.75 ? (
                          <Badge tone="warning">Unclear — please verify</Badge>
                        ) : (
                          <Badge tone={f.confidence > 0.9 ? "success" : "warning"}>{fmtPct(f.confidence)}</Badge>
                        )}
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </>
          )}
        </Card>
      </div>
    </div>
  );
}

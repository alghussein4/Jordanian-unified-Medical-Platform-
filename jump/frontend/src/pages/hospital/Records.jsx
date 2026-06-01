import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { Card, Button, Badge, PageHeader, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtPct, redactNationalId } from "../../lib/format";

export default function Records() {
  const { t } = useT();
  const [patients, setPatients] = useState([]);
  const [patientId, setPatientId] = useState("");
  const [kind, setKind] = useState("lab_report");
  const [file, setFile] = useState(null);
  const [fileError, setFileError] = useState("");
  const [doc, setDoc] = useState(null);
  const [busy, setBusy] = useState(false);
  const [uploadError, setUploadError] = useState("");

  useEffect(() => {
    api.get("/patients/").then((r) => {
      setPatients(r.data);
      if (r.data[0]) setPatientId(r.data[0].id);
    });
  }, []);

  const isImaging = kind === "imaging";

  function onFileChange(e) {
    const f = e.target.files?.[0] || null;
    setFileError("");
    if (f && !isImaging && f.type !== "application/pdf") {
      setFile(null);
      setFileError("Only PDF documents are accepted.");
      return;
    }
    setFile(f);
  }

  async function upload(e) {
    e.preventDefault();
    setUploadError("");
    if (!file) {
      setFileError("Please choose a file to upload.");
      return;
    }
    if (!isImaging && file.type !== "application/pdf") {
      setFileError("Only PDF documents are accepted.");
      return;
    }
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
      <PageHeader title={t("nav_records")} subtitle="Upload prescriptions, lab reports, and radiology notes. Extraction is automatic." />
      <div className="grid lg:grid-cols-2 gap-4">
        <Card>
          <h2 className="display text-lg font-semibold mb-4">{t("records_upload")}</h2>
          {patients.length === 0 && (
            <div className="mb-3 rounded-xl border border-[color-mix(in_oklch,var(--color-warning)_30%,transparent)] bg-[color-mix(in_oklch,var(--color-warning)_8%,var(--color-surface))] p-3 text-sm">
              {t("records_no_patients")}
            </div>
          )}
          <form onSubmit={upload} className="space-y-3">
            <div>
              <label>Patient</label>
              <select value={patientId} onChange={(e)=>setPatientId(e.target.value)} disabled={patients.length === 0}>
                {patients.length === 0 && <option value="">— No patients —</option>}
                {patients.map((p)=>(<option key={p.id} value={p.id}>{p.full_name_en} · {redactNationalId(p.national_id)}</option>))}
              </select>
            </div>
            <div>
              <label>Document kind</label>
              <select value={kind} onChange={(e)=>setKind(e.target.value)}>
                <option value="lab_report">Lab report</option>
                <option value="prescription">Prescription</option>
                <option value="radiology_report">Radiology report</option>
                <option value="imaging">Imaging</option>
              </select>
            </div>
            <div>
              <label>{t("records_choose_file")}</label>
              <input
                type="file"
                accept={isImaging ? "image/*,.dcm" : "application/pdf"}
                onChange={onFileChange}
              />
              <p className="text-xs text-muted mt-1">
                {isImaging
                  ? "Imaging files only. Round 1 of the demo runs deterministic extraction without storing PHI."
                  : "PDF documents only. Round 1 of the demo runs deterministic extraction without storing PHI."}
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
        </Card>
      </div>
    </div>
  );
}

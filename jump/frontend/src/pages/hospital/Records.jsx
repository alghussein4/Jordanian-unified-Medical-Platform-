import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { Card, Button, Badge, PageHeader, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtPct } from "../../lib/format";

export default function Records() {
  const { t } = useT();
  const [patients, setPatients] = useState([]);
  const [patientId, setPatientId] = useState("");
  const [kind, setKind] = useState("lab_report");
  const [file, setFile] = useState(null);
  const [doc, setDoc] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get("/patients/").then((r) => {
      setPatients(r.data);
      if (r.data[0]) setPatientId(r.data[0].id);
    });
  }, []);

  async function upload(e) {
    e.preventDefault();
    setBusy(true);
    setDoc(null);
    try {
      const fd = new FormData();
      fd.append("patient", patientId);
      fd.append("kind", kind);
      if (file) fd.append("file", file);
      const { data } = await api.post("/records/documents/", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setDoc(data);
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
                {patients.map((p)=>(<option key={p.id} value={p.id}>{p.full_name_en} · {p.national_id}</option>))}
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
              <input type="file" onChange={(e)=>setFile(e.target.files?.[0] || null)} />
              <p className="text-xs text-muted mt-1">PDFs, images, DICOM. Round 1 of the demo runs deterministic extraction without storing PHI.</p>
            </div>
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
              <ul className="divide-y divide-border">
                {doc.extracted_fields.map((f) => (
                  <li key={f.id} className="py-2 flex items-center justify-between">
                    <div>
                      <p className="text-xs uppercase text-muted tracking-wider">{f.field_key}</p>
                      <p className="font-medium mono">{f.field_value}</p>
                    </div>
                    <Badge tone={f.confidence > 0.9 ? "success" : "warning"}>{fmtPct(f.confidence)}</Badge>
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

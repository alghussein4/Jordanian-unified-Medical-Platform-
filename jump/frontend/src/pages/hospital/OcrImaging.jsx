import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { Card, Button, Badge, PageHeader, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtPct } from "../../lib/format";

const SEVERITY_TONE = { info: "info", warning: "warning", critical: "critical" };

export default function OcrImaging() {
  const { t } = useT();
  const [patients, setPatients] = useState([]);
  const [patientId, setPatientId] = useState("");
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
      fd.append("kind", "imaging");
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
      <PageHeader title={t("nav_imaging")} subtitle="CT, MRI, and ultrasound — read in seconds, structured for action." />
      <div className="rounded-xl border border-border bg-surface-2/40 px-4 py-3 mb-4 text-xs text-muted flex items-start gap-3">
        <span className="mt-0.5 text-primary"><Icon.Info /></span>
        <div>
          <strong className="text-fg">AI-assisted reading.</strong> Findings are produced by Anthropic Claude vision in real time from the uploaded image. This is a general-purpose vision model, not an FDA / CE-marked radiology device — treat output as decision support, not diagnosis. If the AI service is unavailable, the page falls back to illustrative scenarios picked from the filename.
        </div>
      </div>
      <div className="grid lg:grid-cols-3 gap-4">
        <Card>
          <h2 className="display text-lg font-semibold mb-4">Upload imaging</h2>
          <form onSubmit={upload} className="space-y-3">
            <div>
              <label>Patient</label>
              <select value={patientId} onChange={(e)=>setPatientId(e.target.value)}>
                {patients.map((p)=>(<option key={p.id} value={p.id}>{p.full_name_en}</option>))}
              </select>
            </div>
            <div>
              <label>Image / DICOM</label>
              <input type="file" onChange={(e)=>setFile(e.target.files?.[0] || null)} />
              <p className="text-xs text-muted mt-1">Tip: include a body part or pathology in the filename (e.g. <code>kidney_stone.jpg</code>, <code>lung_nodule.png</code>) and the demo will pick the matching scenario.</p>
            </div>
            <Button type="submit" disabled={busy || !patientId}>
              {busy ? t("records_processing") : "Analyse"}
            </Button>
          </form>
        </Card>

        <Card className="lg:col-span-2">
          <h2 className="display text-lg font-semibold mb-4">{t("records_findings")}</h2>
          {!doc && !busy && <p className="text-sm text-muted">Upload a study to see findings.</p>}
          {busy && <LoadingBlock label={t("records_processing")} />}
          {doc && (
            <div className="space-y-3">
              {doc.imaging_findings.map((f) => (
                <div key={f.id} className="rounded-xl border border-border p-4">
                  <div className="flex items-center justify-between">
                    <p className="font-semibold">{f.title}</p>
                    <div className="flex items-center gap-2">
                      <Badge tone={SEVERITY_TONE[f.severity] || "muted"}>{f.severity}</Badge>
                      <span className="text-xs text-muted">{fmtPct(f.confidence)}</span>
                    </div>
                  </div>
                  <p className="text-sm text-muted mt-1">{f.description}</p>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

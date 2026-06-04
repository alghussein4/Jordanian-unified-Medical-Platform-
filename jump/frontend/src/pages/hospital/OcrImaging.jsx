import { useEffect, useRef, useState } from "react";
import { api } from "../../lib/api";
import { Card, Button, Badge, PageHeader, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtPct, redactNationalId } from "../../lib/format";

const SEVERITY_TONE = { info: "info", warning: "warning", critical: "critical" };

const FIELD_LABELS = {
  kidney_length_cm:          "Kidney length (cm)",
  cortical_thickness_mm:     "Cortical thickness (mm)",
  parenchymal_thickness_mm:  "Parenchymal thickness (mm)",
  echogenicity_grade:        "Echogenicity grade (0–3)",
  resistive_index:           "Resistive index",
  hydronephrosis_grade:      "Hydronephrosis grade",
  cysts_present:             "Cysts detected",
  calculi_present:           "Calculi detected",
  hydronephrosis_present:    "Hydronephrosis present",
  steatosis_grade:           "Hepatic steatosis grade (0–3)",
  portal_vein_diameter_mm:   "Portal vein diameter (mm)",
  portal_vein_velocity_cms:  "Portal vein velocity (cm/s)",
  liver_size_cm:             "Liver size (cm)",
  ascites_present:           "Ascites detected",
  increased_echogenicity:    "Increased liver echogenicity",
  cirrhosis_features:        "Cirrhosis features",
  splenomegaly:              "Splenomegaly",
  gallbladder_normal:        "Gallbladder normal",
};

const NORMAL_RANGES = {
  kidney_length_cm:         "Normal: 9–13 cm",
  cortical_thickness_mm:    "Normal: 7–10 mm",
  parenchymal_thickness_mm: "Normal: 15–20 mm",
  resistive_index:          "Normal: 0.60–0.70 (>0.80 = disease)",
  portal_vein_diameter_mm:  "Normal: <13 mm",
  portal_vein_velocity_cms: "Normal: 15–40 cm/s",
  liver_size_cm:            "Normal: ≤15.5 cm",
};

export default function OcrImaging() {
  const { t: _t } = useT();
  const [patients, setPatients] = useState([]);
  const [patientId, setPatientId] = useState("");
  const [query, setQuery] = useState("");
  const [focused, setFocused] = useState(false);
  const [file, setFile] = useState(null);
  const [doc, setDoc] = useState(null);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState("fields");
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState(null);
  const [asking, setAsking] = useState(false);
  const bottomRef = useRef(null);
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

  function selectPatient(p) {
    setPatientId(p.id);
    setQuery(p.full_name_en);
    setFocused(false);
  }

  function onQueryChange(e) {
    setQuery(e.target.value);
    setPatientId("");
    setFocused(true);
  }

  async function upload(e) {
    e.preventDefault();
    if (!patientId) return;
    setBusy(true);
    setDoc(null);
    setAnswer(null);
    try {
      // Images (ultrasound/CT/MRI/X-ray captures) get real AI vision analysis;
      // PDF reports go through on-device OCR + structured field extraction.
      const isImage = !!file && /^image\//.test(file.type || "");
      const fd = new FormData();
      fd.append("patient", patientId);
      fd.append("kind", isImage ? "imaging" : "radiology_report");
      if (file) fd.append("file", file);
      const { data } = await api.post("/records/documents/", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setDoc(data);
      setTab("fields");
    } finally {
      setBusy(false);
    }
  }

  async function askQuestion(e) {
    e.preventDefault();
    if (!question.trim() || !patientId) return;
    setAsking(true);
    setAnswer(null);
    try {
      const { data } = await api.post("/records/ask/", {
        patient_id: patientId,
        question: question.trim(),
      });
      setAnswer(data);
      setTimeout(() => bottomRef.current?.scrollIntoView({ behavior: "smooth" }), 100);
    } catch (_err) {
      setAnswer({ answer: "Failed to get an answer. Please try again.", citations: [], model_used: "error" });
    } finally {
      setAsking(false);
    }
  }

  const fields = doc?.extracted_fields || [];
  const hasOcrFields = fields.some((f) => FIELD_LABELS[f.field_key]);
  const organLabel = doc?.organ_focus === "kidney" ? "Kidney" : doc?.organ_focus === "liver" ? "Liver" : null;

  return (
    <div>
      <PageHeader
        title="Ultrasound Report Analysis"
        subtitle="Upload a kidney or liver ultrasound report (PDF or image). The system extracts structured findings and lets you ask clinical questions."
      />

      <div className="rounded-xl border border-border bg-surface-2/40 px-4 py-3 mb-4 text-xs text-muted flex items-start gap-3">
        <span className="mt-0.5 text-primary"><Icon.Info /></span>
        <div>
          <strong className="text-fg">AI-assisted analysis.</strong> Image uploads are read by a vision model; PDF reports are extracted via on-device OCR and regex. Questions are answered by a medical-specialised LLM. This is decision support only — not a diagnostic device. Always confirm with the treating physician.
        </div>
      </div>

      <div className="grid lg:grid-cols-3 gap-4">

        <Card>
          <h2 className="display text-lg font-semibold mb-4">Upload report</h2>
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
                  <Icon.Check /> Selected patient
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
              {focused && q.length > 0 && matches.length === 0 && !patientId && (
                <p className="text-xs text-muted mt-1">No patient matches “{query.trim()}”.</p>
              )}
            </div>
            <div>
              <label>Report file</label>
              <input type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={(e) => setFile(e.target.files?.[0] || null)} />
              <p className="text-xs text-muted mt-1">
                Upload an image (ultrasound/CT/MRI/X-ray capture) for AI vision analysis, or a PDF report for on-device OCR field extraction. For PDF reports, include &quot;kidney&quot; or &quot;liver&quot; in the filename for best results.
              </p>
            </div>
            <Button type="submit" disabled={busy || !patientId || !file}>
              {busy ? "Analysing…" : "Extract & Analyse"}
            </Button>
          </form>

          {doc && (
            <div className="mt-6 pt-5 border-t border-border">
              <h2 className="display text-base font-semibold mb-3">Ask a clinical question</h2>
              <p className="text-xs text-muted mb-3">
                Powered by a medical-specialised LLM. Searches across all reports for this patient.
              </p>
              <form onSubmit={askQuestion} className="space-y-2">
                <textarea
                  className="w-full rounded-lg border border-border bg-surface p-2 text-sm resize-none"
                  rows={3}
                  placeholder="e.g. Has the cortical thickness changed? What is the steatosis grade?"
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  maxLength={500}
                />
                <Button type="submit" disabled={asking || !question.trim()}>
                  {asking ? "Thinking…" : "Ask"}
                </Button>
              </form>
            </div>
          )}
        </Card>

        <Card className="lg:col-span-2">
          {!doc && !busy && (
            <div className="flex flex-col items-center justify-center h-48 text-muted text-sm gap-2">
              <Icon.Info />
              <span>Upload a report to see extracted findings.</span>
            </div>
          )}
          {busy && <LoadingBlock label="Extracting text and fields…" />}

          {doc && (
            <div>
              <div className="flex items-center gap-3 mb-4">
                <h2 className="display text-lg font-semibold">Results</h2>
                {organLabel && <Badge tone="info">{organLabel}</Badge>}
                <span className="text-xs text-muted ml-auto">Doc #{doc.id}</span>
              </div>

              <div className="flex gap-1 mb-4 border-b border-border">
                {["fields", "raw", "ask"].map((tk) => (
                  <button
                    key={tk}
                    onClick={() => setTab(tk)}
                    className={`px-3 py-1.5 text-sm rounded-t-lg transition-colors ${tab === tk ? "bg-primary text-primary-fg font-medium" : "text-muted hover:text-fg"}`}
                  >
                    {tk === "fields" ? "Structured Fields" : tk === "raw" ? "Raw OCR Text" : "AI Answer"}
                  </button>
                ))}
              </div>

              {tab === "fields" && (
                <div>
                  {hasOcrFields ? (
                    <div className="grid sm:grid-cols-2 gap-2">
                      {fields.filter(f => FIELD_LABELS[f.field_key]).map((f) => (
                        <div key={f.id} className="rounded-xl border border-border p-3">
                          <p className="text-xs text-muted font-medium">{FIELD_LABELS[f.field_key]}</p>
                          <p className="text-sm font-semibold mt-0.5">{f.field_value}</p>
                          <div className="flex items-center gap-2 mt-1">
                            <span className="text-xs text-muted">{fmtPct(f.confidence)} confidence</span>
                            {NORMAL_RANGES[f.field_key] && (
                              <span className="text-xs text-muted">· {NORMAL_RANGES[f.field_key]}</span>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-sm text-muted">No structured fields were extracted. The report may not contain recognisable kidney or liver ultrasound terminology, or OCR quality may be low. Check the Raw OCR Text tab.</p>
                  )}

                  {doc.imaging_findings?.length > 0 && (
                    <div className="mt-4">
                      <h3 className="text-sm font-semibold mb-2 text-muted uppercase tracking-wide">Imaging findings</h3>
                      <div className="space-y-2">
                        {doc.imaging_findings.map((f) => (
                          <div key={f.id} className="rounded-xl border border-border p-3">
                            <div className="flex items-center justify-between">
                              <p className="font-semibold text-sm">{f.title}</p>
                              <div className="flex items-center gap-2">
                                <Badge tone={SEVERITY_TONE[f.severity] || "muted"}>{f.severity}</Badge>
                                <span className="text-xs text-muted">{fmtPct(f.confidence)}</span>
                              </div>
                            </div>
                            <p className="text-sm text-muted mt-1">{f.description}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {tab === "raw" && (
                <div>
                  {doc.raw_text ? (
                    <pre className="text-xs text-fg bg-surface-2 rounded-xl p-4 overflow-auto max-h-96 whitespace-pre-wrap font-mono leading-relaxed">
                      {doc.raw_text}
                    </pre>
                  ) : (
                    <p className="text-sm text-muted">Raw OCR text is only available for ultrasound reports uploaded with &quot;kidney&quot; or &quot;liver&quot; in the filename.</p>
                  )}
                </div>
              )}

              {tab === "ask" && (
                <div>
                  {!answer && !asking && (
                    <p className="text-sm text-muted">Use the &quot;Ask a clinical question&quot; panel on the left to query this patient&apos;s reports.</p>
                  )}
                  {asking && <LoadingBlock label="Reading the reports…" />}
                  {answer && (
                    <div className="space-y-3">
                      <div className="rounded-xl border border-border p-4 bg-surface-2/40">
                        <p className="text-sm leading-relaxed">{answer.answer}</p>
                        <p className="text-xs text-muted mt-2">
                          Model: {answer.model_used} · {answer.chunks_retrieved} chunk(s) retrieved
                        </p>
                      </div>
                      {answer.citations?.length > 0 && (
                        <div>
                          <p className="text-xs font-semibold text-muted uppercase tracking-wide mb-2">Sources used</p>
                          {answer.citations.map((c, i) => (
                            <blockquote key={i} className="border-l-2 border-primary pl-3 text-xs text-muted italic mb-1">
                              &ldquo;{c}&rdquo;
                            </blockquote>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                  <div ref={bottomRef} />
                </div>
              )}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

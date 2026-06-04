import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { Card, Button, Badge, PageHeader, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { fmtPct } from "../../lib/format";

const ORGAN_META = {
  kidney: { label: "Kidney", dot: "#ef5350" },
  liver: { label: "Liver", dot: "#66bb6a" },
};

export default function Ultrasound() {
  const [patientName, setPatientName] = useState("");
  const [organType, setOrganType] = useState("general");
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [showOverlay, setShowOverlay] = useState(true);
  const [health, setHealth] = useState(null);

  useEffect(() => {
    api.get("/ultrasound/health/").then((r) => setHealth(r.data)).catch(() => setHealth(null));
  }, []);

  function onFile(e) {
    const f = e.target.files?.[0] || null;
    setFile(f);
    setResult(null);
    setError(null);
    setPreview(f ? URL.createObjectURL(f) : null);
  }

  async function analyse(e) {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setResult(null);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("image", file);
      fd.append("organ_type", organType);
      if (patientName.trim()) fd.append("patient_name", patientName.trim());
      const { data } = await api.post("/ultrasound/segment/", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setResult(data);
      setShowOverlay(true);
    } catch (err) {
      setError(err?.response?.data?.error || "Segmentation failed. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  const notLoaded = result?.status === "model_not_loaded";
  const ok = result?.status === "ok";
  const stats = result?.organ_stats || {};

  return (
    <div>
      <PageHeader
        title="Ultrasound Organ Segmentation"
        subtitle="Upload an abdominal ultrasound image to segment kidney and liver regions using an on-device AI vision model."
      />

      <div className="rounded-xl border border-border bg-surface-2/40 px-4 py-3 mb-4 text-xs text-muted flex items-start gap-3">
        <span className="mt-0.5 text-primary"><Icon.Info /></span>
        <div>
          <strong className="text-fg">On-device AI segmentation.</strong> The model
          (EchoCare / SwinUNETR) runs entirely on the server — your image never
          leaves it. This is decision support only, not a diagnostic device. Always
          confirm with the treating physician.
        </div>
      </div>

      <div className="grid lg:grid-cols-3 gap-4">
        <Card>
          <div className="flex items-center justify-between mb-4">
            <h2 className="display text-lg font-semibold">Upload image</h2>
            {health && (
              <Badge tone={health.weights_present ? "success" : "muted"}>
                {health.weights_present ? "Model ready" : "Model not loaded"}
              </Badge>
            )}
          </div>

          <form onSubmit={analyse} className="space-y-3">
            <div>
              <label>Patient name (optional)</label>
              <input
                type="text"
                value={patientName}
                placeholder="e.g. Ahmad Khalil"
                autoComplete="off"
                onChange={(e) => setPatientName(e.target.value)}
              />
            </div>

            <div>
              <label>Organ focus</label>
              <select value={organType} onChange={(e) => setOrganType(e.target.value)}>
                <option value="general">General (kidney + liver)</option>
                <option value="kidney">Kidney</option>
                <option value="liver">Liver</option>
              </select>
            </div>

            <div>
              <label>Ultrasound image</label>
              <input type="file" accept=".jpg,.jpeg,.png" onChange={onFile} />
              <p className="text-xs text-muted mt-1">
                PNG or JPG capture of an abdominal ultrasound.
              </p>
            </div>

            {preview && (
              <div className="rounded-xl border border-border overflow-hidden">
                <img src={preview} alt="Selected ultrasound" className="w-full object-contain max-h-56 bg-black" />
              </div>
            )}

            <Button type="submit" disabled={busy || !file}>
              {busy ? "Analysing…" : "Run Segmentation"}
            </Button>
          </form>

          {error && (
            <p className="mt-3 text-sm text-[var(--color-danger)] bg-surface-2/60 border border-border rounded-lg px-3 py-2">
              {error}
            </p>
          )}
        </Card>

        <Card className="lg:col-span-2">
          {!result && !busy && (
            <div className="flex flex-col items-center justify-center h-48 text-muted text-sm gap-2">
              <Icon.Image />
              <span>Upload an ultrasound image to see segmentation results.</span>
            </div>
          )}

          {busy && <LoadingBlock label="Running on-device segmentation…" />}

          {notLoaded && (
            <div className="flex flex-col items-center justify-center h-48 text-center gap-3 px-6">
              <span className="text-primary"><Icon.Info /></span>
              <div>
                <p className="font-semibold text-fg">Segmentation model not loaded</p>
                <p className="text-sm text-muted mt-1">
                  {result.message || "No trained checkpoint is installed yet."} The
                  feature is fully wired — drop a trained SwinUNETR checkpoint at the
                  configured weights path and it activates automatically. No
                  fabricated output is ever shown.
                </p>
              </div>
            </div>
          )}

          {ok && (
            <div>
              <div className="flex items-center gap-3 mb-4">
                <h2 className="display text-lg font-semibold">Segmentation output</h2>
                <Button variant="ghost" size="sm" onClick={() => setShowOverlay((v) => !v)}>
                  {showOverlay ? "Hide overlay" : "Show overlay"}
                </Button>
                <span className="text-xs text-muted ml-auto">{result.device}</span>
              </div>

              <div className="grid sm:grid-cols-2 gap-4">
                <div className="relative rounded-xl border border-border overflow-hidden bg-black">
                  <img src={result.original_image} alt="Ultrasound" className="w-full block" />
                  {showOverlay && (
                    <img
                      src={result.segmentation_overlay}
                      alt="Segmentation overlay"
                      className="absolute inset-0 w-full h-full"
                    />
                  )}
                </div>

                <div className="space-y-2">
                  {Object.entries(ORGAN_META).map(([key, meta]) => {
                    const s = stats[key];
                    return (
                      <div key={key} className="rounded-xl border border-border p-3">
                        <div className="flex items-center justify-between">
                          <span className="flex items-center gap-2 font-medium text-sm">
                            <span className="inline-block w-3 h-3 rounded-full" style={{ background: meta.dot }} />
                            {meta.label}
                          </span>
                          <Badge tone={s?.detected ? "success" : "muted"}>
                            {s?.detected ? "Detected" : "Not detected"}
                          </Badge>
                        </div>
                        {s && (
                          <div className="flex items-center gap-3 mt-2 text-xs text-muted">
                            <span>Coverage: {s.coverage_pct}%</span>
                            <span>· Confidence: {fmtPct(s.confidence)}</span>
                          </div>
                        )}
                      </div>
                    );
                  })}
                  <p className="text-xs text-muted pt-1">Model: {result.model}</p>
                </div>
              </div>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

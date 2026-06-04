import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { Card, Button, Badge, PageHeader, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtPct, organLabel } from "../../lib/format";

const TABS = [
  { key: "viability", label: "intel_viability" },
  { key: "recipient_risk", label: "intel_recipient_risk" },
  { key: "drug", label: "intel_drug" },
];

const ORGANS = ["kidney", "liver"];
const _VERDICT_TONE = { suitable: "success", caution: "warning", not_suitable: "danger" };

export default function Intelligence() {
  const { t } = useT();
  const [tab, setTab] = useState("viability");
  const [donors, setDonors] = useState([]);
  const [patients, setPatients] = useState([]);
  const [donorId, setDonorId] = useState("");
  const [organ, setOrgan] = useState("kidney");
  const [recipientId, setRecipientId] = useState("");
  const [drug, setDrug] = useState("Clarithromycin");
  const [out, setOut] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    Promise.all([
      api.get("/coordination/donors/").then((r) => {
        setDonors(r.data);
        if (r.data[0]) setDonorId(r.data[0].id);
      }),
      api.get("/patients/").then((r) => {
        setPatients(r.data);
        if (r.data[0]) setRecipientId(r.data[0].id);
      }),
    ]);
  }, []);

  async function run() {
    setBusy(true);
    setOut(null);
    try {
      if (tab === "viability") {
        const { data } = await api.post("/intelligence/suitability", { donor_id: donorId, organ });
        setOut({ kind: "viability", data });
      } else if (tab === "recipient_risk") {
        const { data } = await api.post("/intelligence/recipient-risk", { recipient_patient_id: recipientId });
        setOut({ kind: "risk", data });
      } else if (tab === "drug") {
        const { data } = await api.post("/intelligence/drug-interaction", { recipient_patient_id: recipientId, candidate_drug: drug });
        setOut({ kind: "drug", data });
      }
    } finally { setBusy(false); }
  }

  return (
    <div>
      <PageHeader title={t("nav_intelligence")} subtitle="AI-assisted donor suitability, recipient survival prediction, and immunosuppression safety checks." />
      <div className="flex flex-wrap gap-2 mb-4">
        {TABS.map((tb) => (
          <button
            key={tb.key}
            onClick={() => { setTab(tb.key); setOut(null); }}
            className={`rounded-full border px-4 py-2 text-sm transition ${tab === tb.key ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]" : "border-border hover:bg-elevated"}`}
          >{t(tb.label)}</button>
        ))}
      </div>

      <div className="grid lg:grid-cols-2 gap-4">
        <Card>
          <h2 className="display text-lg font-semibold mb-4">Inputs</h2>
          {tab === "viability" && (
            <>
              <div>
                <label>Donor</label>
                <select value={donorId} onChange={(e)=>setDonorId(e.target.value)}>
                  {donors.map((d)=> <option key={d.id} value={d.id}>#{d.id} · {d.kind} · {d.status}</option>)}
                </select>
              </div>
              <div className="mt-3">
                <label>Organ</label>
                <select value={organ} onChange={(e)=>setOrgan(e.target.value)}>
                  {ORGANS.map((o)=> <option key={o} value={o}>{organLabel(o)}</option>)}
                </select>
              </div>
            </>
          )}
          {tab === "recipient_risk" && (
            <div>
              <label>Recipient</label>
              <select value={recipientId} onChange={(e)=>setRecipientId(e.target.value)}>
                {patients.map((p)=> <option key={p.id} value={p.id}>{p.full_name_en}</option>)}
              </select>
            </div>
          )}
          {tab === "drug" && (
            <>
              <div>
                <label>Recipient</label>
                <select value={recipientId} onChange={(e)=>setRecipientId(e.target.value)}>
                  {patients.map((p)=> <option key={p.id} value={p.id}>{p.full_name_en}</option>)}
                </select>
              </div>
              <div className="mt-3">
                <label>Candidate drug</label>
                <input value={drug} onChange={(e)=>setDrug(e.target.value)} placeholder={t("intel_drug_placeholder")} />
                <p className="text-xs text-muted mt-1">{t("intel_drug_source")}</p>
              </div>
            </>
          )}
          <Button onClick={run} disabled={busy} className="mt-4">
            {busy ? t("loading") : <>{t("intel_run")} <Icon.ArrowRight /></>}
          </Button>
        </Card>

        <Card>
          <h2 className="display text-lg font-semibold mb-4">Result</h2>
          {!out && !busy && <p className="text-sm text-muted">Run an analysis to see results.</p>}
          {busy && <LoadingBlock />}
          {out?.kind === "viability" && (
            <div>
              <div className="flex items-center gap-2 mb-3">
                <Badge tone={out.data.score >= 0.7 ? "success" : out.data.score >= 0.5 ? "warning" : "danger"}>
                  {fmtPct(out.data.score)}
                </Badge>
                <span className="capitalize font-semibold">{out.data.organ}</span>
              </div>
              <p className="text-sm text-muted">{out.data.recommendation}</p>
              <ul className="mt-3 list-disc list-inside text-sm text-text">
                {out.data.key_factors.map((k, i) => <li key={i}>{k}</li>)}
              </ul>
            </div>
          )}
          {out?.kind === "risk" && (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <Mini label="1-year survival" value={fmtPct(out.data.predicted_1yr_survival)} tone="success" />
                <Mini label="5-year survival" value={fmtPct(out.data.predicted_5yr_survival)} tone="warning" />
              </div>
              <div>
                <p className="text-xs uppercase text-muted">Risk factors</p>
                <ul className="mt-1 list-disc list-inside text-sm">
                  {out.data.risk_factors.map((f, i) => <li key={i}>{f}</li>)}
                </ul>
              </div>
              <p className="text-sm text-muted">{out.data.monitoring_recommendation}</p>
            </div>
          )}
          {out?.kind === "drug" && (
            <div>
              <div className="flex items-center gap-2 mb-2">
                <Badge tone={out.data.severity === "high" ? "danger" : out.data.severity === "moderate" ? "warning" : "success"}>{out.data.severity}</Badge>
                <span className="text-xs text-muted">{t("intel_drug_source")}{out.data.source ? ` · ${out.data.source}` : ""}</span>
              </div>
              <div className="mb-3 rounded-lg border border-border p-3">
                <p className="text-xs uppercase tracking-wider text-muted mb-1">Recipient's current medications</p>
                {(out.data.current_medications || []).length === 0 ? (
                  <p className="text-sm text-muted">No medications on file for this recipient.</p>
                ) : (
                  <div className="flex flex-wrap gap-1.5">
                    {out.data.current_medications.map((m, i) => {
                      const flagged = (out.data.flagged_medications || []).includes(m);
                      return (
                        <Badge key={i} tone={flagged ? "danger" : "muted"}>{m}</Badge>
                      );
                    })}
                  </div>
                )}
              </div>
              {out.data.interactions.length === 0 ? (
                <p className="text-sm text-muted">No interactions reported in openFDA for this drug.</p>
              ) : (
                <ul className="mt-1 space-y-2">
                  {out.data.interactions.map((it, i) => (
                    <li key={i} className="rounded-lg border border-border p-3 text-sm">
                      <p className="font-semibold">{it.drug}</p>
                      <p className="text-muted">{it.interaction}</p>
                    </li>
                  ))}
                </ul>
              )}
              {out.data.alternative_suggestion && (
                <p className="text-sm text-muted mt-3">{out.data.alternative_suggestion}</p>
              )}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

function Mini({ label, value, tone: _tone }) {
  return (
    <div className="rounded-xl border border-border p-3">
      <p className="text-xs uppercase tracking-wider text-muted">{label}</p>
      <p className="mt-1 display text-2xl font-semibold">{value}</p>
    </div>
  );
}

import { useCallback, useEffect, useState } from "react";
import { api } from "../../lib/api";
import { Card, Badge, Button, PageHeader, LoadingBlock } from "../../components/UI";
import { JordanMap } from "../../components/JordanMap";
import { useT } from "../../lib/i18n";
import { fmtDateTime } from "../../lib/format";
import {
  ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid, LineChart, Line,
} from "recharts";

const tooltipStyle = {
  background: "var(--color-elevated)",
  border: "1px solid var(--color-border)",
  borderRadius: 12,
  fontSize: 12,
};

export default function Surveillance() {
  const { t } = useT();
  const [snapshots, setSnapshots] = useState([]);
  const [outbreaks, setOutbreaks] = useState([]);
  const [govs, setGovs] = useState([]);
  const [util, setUtil] = useState([]);
  const [mort, setMort] = useState([]);
  const [loading, setLoading] = useState(true);
  const [hospitals, setHospitals] = useState([]);
  const [scope, setScope] = useState("");
  const [insights, setInsights] = useState([]);
  const [insightsAt, setInsightsAt] = useState(null);
  const [insightsLoading, setInsightsLoading] = useState(true);
  const [actionDraft, setActionDraft] = useState(null);

  useEffect(() => {
    Promise.all([
      api.get("/surveillance/outbreaks").then((r)=>setOutbreaks(r.data)),
      api.get("/surveillance/governorates").then((r)=>setGovs(r.data)),
      api.get("/surveillance/utilization").then((r)=>setUtil(r.data)),
      api.get("/surveillance/mortality").then((r)=>setMort(r.data)),
    ]).finally(()=>setLoading(false));
  }, []);

  const loadInsights = useCallback(() => {
    setInsightsLoading(true);
    api.get("/surveillance/insights")
      .then((r) => {
        setInsights(r.data.suggestions || []);
        setInsightsAt(r.data.generated_at || null);
      })
      .catch(() => { setInsights([]); setInsightsAt(null); })
      .finally(() => setInsightsLoading(false));
  }, []);

  useEffect(() => { loadInsights(); }, [loadInsights]);

  // Readiness snapshots are re-fetched whenever the MoH hospital scope changes
  // so a single facility can be isolated via the backend ?hospital= filter.
  useEffect(() => {
    const url = scope ? `/surveillance/hospitals?hospital=${scope}` : "/surveillance/hospitals";
    api.get(url).then((r) => setSnapshots(r.data)).catch(() => setSnapshots([]));
  }, [scope]);

  // attach hospital lat/lng from snapshots' hospital field already; we have name, governorate. Need lat/lng. Patch by querying hospitals separately.
  const [hospitalCoords, setHospitalCoords] = useState({});
  useEffect(() => {
    api.get("/hospitals").then((r) => {
      setHospitals(r.data || []);
      const map = {};
      for (const h of r.data) map[h.id] = { lat: h.lat, lng: h.lng };
      setHospitalCoords(map);
    });
  }, []);

  const decoratedSnapshots = snapshots.map((s) => ({
    ...s,
    lat: hospitalCoords[s.hospital]?.lat,
    lng: hospitalCoords[s.hospital]?.lng,
  }));

  const decoratedOutbreaks = outbreaks.map((o) => {
    const g = govs.find((g) => g.id === o.governorate);
    return { ...o, lat: g?.centroid_lat, lng: g?.centroid_lng };
  });

  const utilSeries = util.slice().reverse().map((u) => ({
    period: u.period_month,
    expired: u.expired_count,
    refused: u.family_refused_count,
    unsuitable: u.unsuitable_count,
    no_match: u.no_match_count,
  }));

  // group mortality by period summing across organs
  const mortGrouped = Object.values(
    mort.reduce((acc, m) => {
      acc[m.period_month] = acc[m.period_month] || { period: m.period_month, deaths: 0, avg_wait: 0, n: 0 };
      acc[m.period_month].deaths += m.deaths_count;
      acc[m.period_month].avg_wait += m.avg_wait_days;
      acc[m.period_month].n += 1;
      return acc;
    }, {})
  ).sort((a,b)=>a.period.localeCompare(b.period)).map((g)=> ({ ...g, avg_wait: Math.round(g.avg_wait / Math.max(1,g.n)) }));

  const lowCapacity = decoratedSnapshots
    .map((s) => {
      const totalBlood = Object.values(s.blood_supply || {}).reduce((a, b) => a + (Number(b) || 0), 0);
      const lowIcu = (s.icu_beds_available ?? 0) < 2;
      const lowBlood = totalBlood < 5;
      return { ...s, totalBlood, lowIcu, lowBlood, isLow: lowIcu || lowBlood };
    })
    .filter((s) => s.isLow);

  return (
    <div>
      <PageHeader
        title={t("nav_surveillance")}
        subtitle="National view: hospital readiness, outbreaks, utilisation, mortality."
        right={
          <div className="flex items-center gap-2">
            <span className="text-xs uppercase tracking-wider text-muted">Hospital scope</span>
            <select
              value={scope}
              onChange={(e) => setScope(e.target.value)}
              className="w-56"
            >
              <option value="">All hospitals (national)</option>
              {hospitals.map((h) => (
                <option key={h.id} value={h.id}>{h.name_en || h.name}</option>
              ))}
            </select>
          </div>
        }
      />
      {scope !== "" && (
        <p className="mb-4 -mt-2 text-xs text-[var(--color-primary)]">
          Readiness scoped to {hospitals.find((h) => String(h.id) === String(scope))?.name_en || "selected hospital"}.
        </p>
      )}

      {!loading && lowCapacity.length > 0 && (
        <Card className="mb-4 border-[color-mix(in_oklch,var(--color-danger)_45%,transparent)] bg-[color-mix(in_oklch,var(--color-danger)_8%,var(--color-surface))]">
          <p className="font-semibold text-[var(--color-danger)]">
            ⚠ {t("surv_alert_low_capacity")} ({lowCapacity.length})
          </p>
          <ul className="mt-2 space-y-1 text-sm">
            {lowCapacity.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{s.hospital_name}</span>
                <span className="text-xs text-muted">· {s.governorate}</span>
                {s.lowIcu && <Badge tone="danger">{t("surv_alert_icu")} ({s.icu_beds_available})</Badge>}
                {s.lowBlood && <Badge tone="danger">{t("surv_alert_blood")} ({s.totalBlood})</Badge>}
              </li>
            ))}
          </ul>
        </Card>
      )}

      {loading ? <Card><LoadingBlock /></Card> : (
        <>
          <div className="grid xl:grid-cols-3 gap-4 mb-4">
            <Card className="xl:col-span-2" padded={false}>
              <div className="p-5 pb-3 flex items-center justify-between">
                <h2 className="display text-lg font-semibold">{t("surv_hospitals")}</h2>
                <div className="flex gap-2 text-xs">
                  <Legend color="var(--color-success)" label="Ready & authorised" />
                  <Legend color="var(--color-warning)" label="Authorised, low capacity" />
                  <Legend color="var(--color-text-muted)" label="Routine care only" />
                  <Legend color="var(--color-danger)" label="Outbreak zone" />
                </div>
              </div>
              <div className="px-5 pb-5">
                <JordanMap
                  governorates={govs}
                  hospitalSnapshots={decoratedSnapshots}
                  outbreaks={decoratedOutbreaks}
                  height={420}
                />
              </div>
            </Card>

            <Card>
              <h2 className="display text-lg font-semibold mb-4">{t("surv_outbreaks")}</h2>
              {outbreaks.length === 0 && <p className="text-sm text-muted">No active outbreaks.</p>}
              <ul className="space-y-3">
                {outbreaks.map((o) => (
                  <li key={o.id} className="rounded-xl border border-[color-mix(in_oklch,var(--color-danger)_30%,transparent)] bg-[color-mix(in_oklch,var(--color-danger)_8%,var(--color-surface))] p-3">
                    <div className="flex items-center justify-between">
                      <p className="font-semibold">{o.disease}</p>
                      <Badge tone="danger">{o.severity}</Badge>
                    </div>
                    <p className="text-xs text-muted mt-1">{o.governorate_name}</p>
                    <p className="text-xs text-text mt-2">{o.transplant_relevance_note}</p>
                  </li>
                ))}
              </ul>
            </Card>
          </div>

          <div className="grid lg:grid-cols-2 gap-4">
            <Card>
              <h2 className="display text-lg font-semibold mb-4">{t("surv_utilization")}</h2>
              <div style={{ height: 240 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={utilSeries}>
                    <CartesianGrid stroke="var(--color-border)" strokeDasharray="3 3" />
                    <XAxis dataKey="period" stroke="var(--color-text-muted)" fontSize={11} />
                    <YAxis stroke="var(--color-text-muted)" fontSize={11} />
                    <Tooltip contentStyle={tooltipStyle} />
                    <Bar dataKey="expired" name="No longer viable" stackId="a" fill="oklch(0.66 0.22 28)" />
                    <Bar dataKey="refused" stackId="a" fill="oklch(0.78 0.16 75)" />
                    <Bar dataKey="unsuitable" stackId="a" fill="oklch(0.74 0.15 158)" />
                    <Bar dataKey="no_match" stackId="a" fill="oklch(0.7 0.18 305)" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <p className="text-xs text-muted mt-2">Why organs go unused, by month.</p>
            </Card>

            <Card>
              <h2 className="display text-lg font-semibold mb-4">{t("surv_mortality")}</h2>
              <div style={{ height: 240 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={mortGrouped}>
                    <CartesianGrid stroke="var(--color-border)" strokeDasharray="3 3" />
                    <XAxis dataKey="period" stroke="var(--color-text-muted)" fontSize={11} />
                    <YAxis stroke="var(--color-text-muted)" fontSize={11} />
                    <Tooltip contentStyle={tooltipStyle} />
                    <Line type="monotone" dataKey="deaths" name={t("surv_deaths")} stroke="var(--color-critical)" strokeWidth={2} dot={false} />
                    <Line type="monotone" dataKey="avg_wait" name={t("surv_avg_wait")} stroke="var(--color-primary)" strokeWidth={2} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <p className="text-xs text-muted mt-2">Deaths and {t("surv_avg_wait")} per month.</p>
            </Card>
          </div>

          <Card className="mt-4">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h2 className="display text-lg font-semibold">Insights &amp; Forecasting</h2>
                <p className="text-xs text-muted">
                  Last updated: {insightsAt ? fmtDateTime(insightsAt) : "—"}
                </p>
              </div>
              <Button variant="secondary" size="sm" onClick={loadInsights} disabled={insightsLoading}>
                {insightsLoading ? t("loading") : "Refresh"}
              </Button>
            </div>

            {insightsLoading ? (
              <LoadingBlock />
            ) : insights.length === 0 ? (
              <p className="text-sm text-muted">No suggestions at this time — surveillance indicators are within normal ranges.</p>
            ) : (
              <div className="grid md:grid-cols-2 gap-3">
                {insights.map((s, i) => {
                  const tone = SEVERITY_TONE[s.severity] || "info";
                  return (
                    <div
                      key={i}
                      className="rounded-xl border p-4"
                      style={{
                        borderColor: `color-mix(in oklch, var(--color-${tone}) 40%, transparent)`,
                        background: `color-mix(in oklch, var(--color-${tone}) 8%, var(--color-surface))`,
                      }}
                    >
                      <div className="flex items-center justify-between mb-1">
                        <span className="text-[0.65rem] uppercase tracking-widest text-muted">{s.category}</span>
                        <Badge tone={tone}>{s.severity}</Badge>
                      </div>
                      <p className="text-sm font-medium">{s.message}</p>
                      <p className="text-xs text-muted mt-2">{s.recommended_action}</p>
                      {s.severity === "critical" && (
                        <Button
                          size="sm"
                          className="mt-3"
                          onClick={() => setActionDraft({
                            title: s.message,
                            text:
                              `URGENT — Ministry of Health coordination notice\n\n` +
                              `Finding: ${s.message}\n\n` +
                              `Recommended action: ${s.recommended_action}\n\n` +
                              `Please confirm receipt and report your facility's status within 6 hours.`,
                          })}
                        >
                          Take Action
                        </Button>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </Card>
        </>
      )}

      {actionDraft && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          onClick={() => setActionDraft(null)}
        >
          <div
            className="w-full max-w-lg rounded-2xl border border-border bg-surface p-5"
            onClick={(e) => e.stopPropagation()}
          >
            <h3 className="display text-lg font-semibold mb-1">Draft alert to hospitals</h3>
            <p className="text-xs text-muted mb-3">{actionDraft.title}</p>
            <textarea
              rows={9}
              value={actionDraft.text}
              onChange={(e) => setActionDraft({ ...actionDraft, text: e.target.value })}
            />
            <div className="mt-4 flex items-center justify-end gap-2">
              <Button variant="ghost" onClick={() => setActionDraft(null)}>{t("back")}</Button>
              <Button onClick={() => setActionDraft(null)}>Send to hospitals</Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

const SEVERITY_TONE = { critical: "danger", warning: "warning", info: "info" };

function Legend({ color, label }) {
  return (
    <span className="inline-flex items-center gap-1 text-muted">
      <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: color }} />{label}
    </span>
  );
}

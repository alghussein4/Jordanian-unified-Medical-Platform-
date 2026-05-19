import { useEffect, useState } from "react";
import {
  AreaChart, Area, BarChart, Bar,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
} from "recharts";
import { api } from "../../lib/api";
import { useT } from "../../lib/i18n";
import { Icon } from "../../components/Icons";
import { Card, PageHeader, StatCard, Badge, Empty, LoadingBlock } from "../../components/UI";

const KIND_TONE = {
  diagnosis: "info",
  medication: "warning",
  lab_result: "success",
  radiology:  "muted",
  surgery:    "danger",
};

const KIND_KEY = {
  diagnosis: "patient_kind_diagnosis",
  medication: "patient_kind_medication",
  lab_result: "patient_kind_lab_result",
  radiology:  "patient_kind_radiology",
  surgery:    "patient_kind_surgery",
};

export default function PatientDashboard() {
  const { t } = useT();

  const [history,  setHistory]  = useState([]);
  const [labs,     setLabs]     = useState([]);
  const [vitals,   setVitals]   = useState([]);
  const [relatives, setRelatives] = useState([]);
  const [loading,  setLoading]  = useState(true);
  const [error,    setError]    = useState("");

  useEffect(() => {
    Promise.all([
      api.get("/patients/my/history/"),
      api.get("/patients/my/labs/"),
      api.get("/patients/my/vitals/"),
      api.get("/patients/my/relatives/"),
    ])
      .then(([h, l, v, r]) => {
        setHistory(h.data);
        setLabs(l.data);
        setVitals(v.data);
        setRelatives(r.data);
      })
      .catch((err) => {
        const msg = err?.response?.data?.detail;
        setError(msg || t("patient_load_failed"));
      })
      .finally(() => setLoading(false));
    // One-shot fetch on mount; `t` is only used inside the catch handler and
    // re-running this effect on locale changes would re-fetch unnecessarily.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (loading) return <div className="p-6"><LoadingBlock label={t("loading")} /></div>;

  if (error) {
    return (
      <div className="p-6">
        <Card>
          <p className="text-[var(--color-danger)] text-sm">{error}</p>
          <p className="mt-1 text-xs text-muted">{t("patient_no_record")}</p>
        </Card>
      </div>
    );
  }

  // Build lab results chart data — one bar per entry, most recent last
  const labChartData = [...labs]
    .reverse()
    .slice(-12)
    .map((e, i) => ({
      name: e.title.length > 14 ? e.title.slice(0, 14) + "…" : e.title,
      index: i + 1,
    }));

  // Build vitals area chart data — group by document date
  const vitalsByDate = vitals.reduce((acc, v) => {
    const date = v.document_date ? v.document_date.slice(0, 10) : "unknown";
    if (!acc[date]) acc[date] = { date };
    const n = parseFloat(v.field_value);
    acc[date][v.field_key] = Number.isFinite(n) ? n : null;
    return acc;
  }, {});
  const vitalsChartData = Object.values(vitalsByDate).sort((a, b) =>
    a.date.localeCompare(b.date)
  );
  const vitalKeys = [...new Set(vitals.map((v) => v.field_key))].slice(0, 4);

  const COLORS = [
    "var(--color-primary)",
    "var(--color-success)",
    "var(--color-warning)",
    "var(--color-accent, var(--color-primary))",
  ];

  return (
    <div>
      <PageHeader
        title={t("patient_dashboard_title")}
        subtitle={t("patient_dashboard_sub")}
      />

      {/* ── Stat cards ─────────────────────────────────────────────────── */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <StatCard
          icon={Icon.Doc}
          label={t("patient_stat_history")}
          value={history.length}
          tone="info"
        />
        <StatCard
          icon={Icon.Beaker}
          label={t("patient_stat_labs")}
          value={labs.length}
          tone="success"
        />
        <StatCard
          icon={Icon.Heart}
          label={t("patient_stat_vitals")}
          value={vitals.length}
          tone="warning"
        />
        <StatCard
          icon={Icon.Users}
          label={t("patient_stat_relatives")}
          value={relatives.length}
          tone="muted"
        />
      </div>

      {/* ── Charts row ─────────────────────────────────────────────────── */}
      <div className="grid lg:grid-cols-2 gap-4 mb-6">

        {/* Vitals over time */}
        <Card>
          <h2 className="text-sm font-semibold mb-4">{t("patient_vitals")}</h2>
          {vitalsChartData.length === 0 ? (
            <p className="text-sm text-muted">{t("patient_empty_vitals")}</p>
          ) : (
            <ResponsiveContainer width="100%" height={220}>
              <AreaChart data={vitalsChartData} margin={{ top: 4, right: 8, left: -20, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" />
                <XAxis dataKey="date" tick={{ fontSize: 10 }} stroke="var(--color-muted)" />
                <YAxis tick={{ fontSize: 10 }} stroke="var(--color-muted)" />
                <Tooltip
                  contentStyle={{
                    background: "var(--color-surface)",
                    border: "1px solid var(--color-border)",
                    borderRadius: "12px",
                    fontSize: "12px",
                  }}
                />
                {vitalKeys.map((key, i) => (
                  <Area
                    key={key}
                    type="monotone"
                    dataKey={key}
                    stroke={COLORS[i % COLORS.length]}
                    fill={COLORS[i % COLORS.length]}
                    fillOpacity={0.12}
                    strokeWidth={2}
                    dot={false}
                  />
                ))}
              </AreaChart>
            </ResponsiveContainer>
          )}
        </Card>

        {/* Lab results count */}
        <Card>
          <h2 className="text-sm font-semibold mb-4">{t("patient_lab_results")}</h2>
          {labChartData.length === 0 ? (
            <p className="text-sm text-muted">{t("patient_empty_labs")}</p>
          ) : (
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={labChartData} margin={{ top: 4, right: 8, left: -20, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--color-border)" />
                <XAxis dataKey="name" tick={{ fontSize: 9 }} stroke="var(--color-muted)" />
                <YAxis tick={{ fontSize: 10 }} stroke="var(--color-muted)" hide />
                <Tooltip
                  contentStyle={{
                    background: "var(--color-surface)",
                    border: "1px solid var(--color-border)",
                    borderRadius: "12px",
                    fontSize: "12px",
                  }}
                />
                <Bar dataKey="index" fill="var(--color-primary)" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          )}
        </Card>
      </div>

      {/* ── Recent history ─────────────────────────────────────────────── */}
      <Card>
        <h2 className="text-sm font-semibold mb-4">{t("patient_recent_history")}</h2>
        {history.length === 0 ? (
          <Empty title={t("patient_empty_history")} />
        ) : (
          <ul className="space-y-3">
            {history.slice(0, 10).map((entry) => (
              <li key={entry.id} className="flex items-start gap-3 p-3 rounded-xl border border-border bg-bg">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <Badge tone={KIND_TONE[entry.kind] || "muted"}>
                      {t(KIND_KEY[entry.kind]) || entry.kind}
                    </Badge>
                    <span className="text-sm font-medium truncate">{entry.title}</span>
                  </div>
                  {entry.body && (
                    <p className="mt-1 text-xs text-muted line-clamp-2">{entry.body}</p>
                  )}
                </div>
                <span className="text-[0.65rem] text-muted whitespace-nowrap mono">
                  {entry.recorded_at ? entry.recorded_at.slice(0, 10) : "—"}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

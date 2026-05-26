import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../lib/api";
import { Card, StatCard, Badge, PageHeader, Button } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtDateTime, organLabel } from "../../lib/format";

export default function Dashboard() {
  const { t } = useT();
  const [patients, setPatients] = useState([]);
  const [matches, setMatches] = useState([]);
  const [_waiting, setWaiting] = useState([]);

  useEffect(() => {
    Promise.all([
      api.get("/patients/").then((r) => setPatients(r.data)).catch(()=>{}),
      api.get("/coordination/matches/").then((r) => setMatches(r.data)).catch(()=>{}),
      api.get("/coordination/waiting-list").then((r) => setWaiting(r.data)).catch(()=>{}),
    ]);
  }, []);

  const pending = matches.filter((m) => m.status === "awaiting_moh");

  return (
    <div>
      <PageHeader
        title={t("dash_title")}
        subtitle={t("dash_subtitle")}
        right={<Button to="/app/patients/new"><Icon.Plus /> {t("patients_new")}</Button>}
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <StatCard icon={Icon.Users} label={t("dash_active_patients")} value={patients.length} sub={t("dash_sub_across_hospital")} tone="info" />
        <StatCard icon={Icon.Doc} label={t("dash_documents_today")} value={Math.max(7, patients.length)} sub={t("dash_sub_24h")} tone="success" />
        <StatCard icon={Icon.Clock} label={t("dash_pending_match")} value={pending.length} sub={`${matches.length} ${t("dash_sub_active_total")}`} tone="warning" />
        <StatCard icon={Icon.Brain} label={t("dash_avg_extract_time")} value="1.2s" sub={t("dash_sub_ocr")} tone="info" />
      </div>

      <div className="grid lg:grid-cols-3 gap-4">
        <Card className="lg:col-span-2">
          <div className="flex items-center justify-between mb-4">
            <h2 className="display text-lg font-semibold">{t("dash_recent_patients")}</h2>
            <Link to="/app/patients" className="text-xs text-[var(--color-primary)]">{t("dash_view_all")}</Link>
          </div>
          <ul className="divide-y divide-border">
            {patients.slice(0, 6).map((p) => (
              <li key={p.id} className="py-3 flex items-center justify-between">
                <div>
                  <p className="font-medium">{p.full_name_en}</p>
                  <p className="text-xs text-muted">{p.governorate} · {p.national_id}</p>
                </div>
                <div className="flex items-center gap-3">
                  <Badge tone="muted">{p.blood_type}</Badge>
                  <Link to="/app/records" className="text-xs text-[var(--color-primary)]">{t("dash_records_link")}</Link>
                </div>
              </li>
            ))}
            {patients.length === 0 && <li className="py-3 text-sm text-muted">{t("dash_no_patients")}</li>}
          </ul>
        </Card>

        <Card>
          <div className="flex items-center justify-between mb-4">
            <h2 className="display text-lg font-semibold">{t("dash_awaiting_moh")}</h2>
            <Link to="/app/coordination" className="text-xs text-[var(--color-primary)]">{t("dash_coordination_link")}</Link>
          </div>
          {pending.length === 0 && <p className="text-sm text-muted">{t("dash_nothing_pending")}</p>}
          <ul className="space-y-3">
            {pending.slice(0, 4).map((m) => (
              <li key={m.id} className="rounded-xl border border-border p-3">
                <div className="flex items-center justify-between">
                  <p className="font-semibold">{organLabel(m.organ)}</p>
                  <Badge tone="warning">{t("dash_awaiting_moh_badge")}</Badge>
                </div>
                <p className="text-xs text-muted mt-1">Score {(m.compatibility_score*100).toFixed(0)}% · {fmtDateTime(m.created_at)}</p>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}

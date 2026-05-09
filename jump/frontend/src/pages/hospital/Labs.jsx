import { useEffect, useMemo, useState } from "react";
import { api } from "../../lib/api";
import { Card, Badge, BloodPill, PageHeader, LoadingBlock } from "../../components/UI";
import { useT } from "../../lib/i18n";

const ORDER = ["O+","O-","A+","A-","B+","B-","AB+","AB-"];

export default function Labs() {
  const { t } = useT();
  const [snapshots, setSnapshots] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get("/surveillance/hospitals").then((r) => setSnapshots(r.data)).finally(()=>setLoading(false));
  }, []);

  const totals = useMemo(() => {
    const out = Object.fromEntries(ORDER.map((b) => [b, 0]));
    for (const s of snapshots) {
      for (const b of ORDER) {
        out[b] += (s.blood_supply?.[b] || 0);
      }
    }
    return out;
  }, [snapshots]);

  return (
    <div>
      <PageHeader title={t("nav_capacity")} subtitle="ICU beds, blood supply, and surgical readiness across Jordanian transplant hospitals." />

      <Card className="mb-4">
        <h2 className="display text-lg font-semibold mb-3">National blood supply</h2>
        <div className="grid grid-cols-4 md:grid-cols-8 gap-3">
          {ORDER.map((b) => (
            <div key={b} className="rounded-xl border border-border p-3 text-center">
              <BloodPill type={b} />
              <p className="display text-2xl font-bold mt-2">{totals[b]}</p>
              <p className="text-[0.65rem] uppercase tracking-widest text-muted">units</p>
            </div>
          ))}
        </div>
      </Card>

      <Card padded={false}>
        <h2 className="display text-lg font-semibold p-4 border-b border-border">By hospital</h2>
        {loading ? <div className="p-5"><LoadingBlock /></div> : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wider text-muted bg-elevated">
                <tr>
                  <th className="px-4 py-3">Hospital</th>
                  <th className="px-4 py-3">Governorate</th>
                  <th className="px-4 py-3">Surgical team</th>
                  <th className="px-4 py-3 text-right">ICU beds</th>
                  {ORDER.map((b)=>(<th key={b} className="px-2 py-3 text-right">{b}</th>))}
                </tr>
              </thead>
              <tbody>
                {snapshots.map((s) => (
                  <tr key={s.id} className="border-t border-border">
                    <td className="px-4 py-3 font-medium">{s.hospital_name}</td>
                    <td className="px-4 py-3">{s.governorate}</td>
                    <td className="px-4 py-3">{s.surgical_team_available ? <Badge tone="success">Available</Badge> : <Badge tone="warning">Off</Badge>}</td>
                    <td className="px-4 py-3 text-right mono">{s.icu_beds_available}</td>
                    {ORDER.map((b)=>(<td key={b} className="px-2 py-3 text-right mono">{s.blood_supply?.[b] || 0}</td>))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

import { useEffect, useMemo, useState } from "react";
import { api } from "../../lib/api";
import { Card, BloodPill, PageHeader } from "../../components/UI";
import { useT } from "../../lib/i18n";

const ORDER = ["O+","O-","A+","A-","B+","B-","AB+","AB-"];

export default function Labs() {
  const { t } = useT();
  const [snapshots, setSnapshots] = useState([]);

  useEffect(() => {
    api.get("/surveillance/hospitals").then((r) => setSnapshots(r.data)).catch(()=>{});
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
      <PageHeader title={t("nav_capacity")} subtitle="National blood supply across Jordanian transplant hospitals." />

      <Card>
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
    </div>
  );
}

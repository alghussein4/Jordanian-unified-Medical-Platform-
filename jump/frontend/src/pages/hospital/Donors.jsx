import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { Card, Badge, PageHeader, Button, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtDateTime } from "../../lib/format";

const TONE = {
  pending: "warning",
  consented: "success",
  unavailable: "danger",
};

const KIND = { deceased: "Deceased", living: "Living", pre_registered: "Pre-Registered" };

export default function Donors() {
  const { t } = useT();
  const [donors, setDonors] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get("/coordination/donors/").then((r) => setDonors(r.data)).finally(()=>setLoading(false));
  }, []);

  return (
    <div>
      <PageHeader
        title={t("nav_donors")}
        subtitle={`${donors.length} donor records on file`}
        right={<Button to="/app/donors/new"><Icon.Plus /> {t("donor_register")}</Button>}
      />
      {loading ? <Card><LoadingBlock /></Card> : (
        <div className="grid md:grid-cols-2 gap-4">
          {donors.map((d) => (
            <Card key={d.id}>
              <div className="flex items-start justify-between">
                <div>
                  <p className="display text-lg font-semibold">
                    {d.patient?.full_name_en || `Donor #${d.id}`}
                  </p>
                  <p className="text-xs text-muted">{KIND[d.kind] || d.kind} · {d.registering_hospital_name || "—"}</p>
                </div>
                <Badge tone={TONE[d.status] || "muted"}>{d.status}</Badge>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {(d.organs_pledged || []).map((o) => (
                  <span key={o} className="text-[0.65rem] uppercase tracking-widest rounded-full border border-border px-2 py-0.5">{o}</span>
                ))}
              </div>
              {d.notes && <p className="mt-3 text-sm text-muted">{d.notes}</p>}
              <p className="mt-3 text-[0.7rem] text-muted">Registered {fmtDateTime(d.registered_at)}</p>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}

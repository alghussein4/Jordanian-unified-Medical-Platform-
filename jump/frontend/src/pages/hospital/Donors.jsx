import { useEffect, useMemo, useState } from "react";
import { api } from "../../lib/api";
import { Card, Badge, PageHeader, Button, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtDateTime, organLabel } from "../../lib/format";

const TONE = {
  pending: "warning",
  consented: "success",
  unavailable: "danger",
};

const KIND = { deceased: "Deceased", living: "Living", pre_registered: "Pre-Registered" };

const MOH_REVIEW_TONE = {
  awaiting_moh: "warning",
  moh_approved: "success",
  moh_rejected: "danger",
};

// Lifecycle tones for the LivingDonorApplication workflow (the records the
// donor-registration wizard actually creates).
const APP_STATUS_TONE = {
  applied: "info",
  workup_in_progress: "info",
  workup_complete: "info",
  submitted_to_moh: "warning",
  moh_approved: "success",
  moh_rejected: "danger",
  surgery_scheduled: "success",
  completed: "success",
  withdrawn: "muted",
};

export default function Donors() {
  const { t } = useT();
  const [view, setView] = useState("all");
  const [donors, setDonors] = useState([]);
  const [applications, setApplications] = useState([]);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const [dn, ap] = await Promise.all([
        api.get("/coordination/donors/"),
        api.get("/coordination/living-donors/"),
      ]);
      setDonors(Array.isArray(dn.data) ? dn.data : dn.data.results || []);
      setApplications(Array.isArray(ap.data) ? ap.data : ap.data.results || []);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  const sortedApplications = useMemo(
    () => [...applications].sort((a, b) => (b.created_at || "").localeCompare(a.created_at || "")),
    [applications]
  );

  return (
    <div>
      <PageHeader
        title={t("nav_donors")}
        subtitle={`${donors.length} donor records · ${applications.length} living-donor applications`}
        right={<Button to="/app/donors/new"><Icon.Plus /> {t("donor_register")}</Button>}
      />

      <div className="flex flex-wrap gap-2 mb-4">
        {[
          { key: "all", label: t("nav_donors") },
          { key: "living", label: t("nav_living_donors") },
        ].map((tb) => (
          <button
            key={tb.key}
            onClick={() => setView(tb.key)}
            className={`rounded-full border px-4 py-2 text-sm transition ${view === tb.key ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]" : "border-border hover:bg-elevated"}`}
          >{tb.label}</button>
        ))}
      </div>

      {view === "all" && (
        loading ? <Card><LoadingBlock /></Card> : donors.length === 0 ? (
          <Card className="text-center"><p className="text-muted">No donor records yet.</p></Card>
        ) : (
          <div className="grid md:grid-cols-2 gap-4">
            {donors.map((d) => (
              <Card key={d.id}>
                <div className="flex items-start justify-between">
                  <div>
                    <p className="display text-lg font-semibold">
                      {d.full_name || d.patient?.full_name_en || `Donor #${d.id}`}
                    </p>
                    <p className="text-xs text-muted">{KIND[d.kind] || d.kind} · {d.registering_hospital_name || "—"}</p>
                  </div>
                  <div className="flex flex-col items-end gap-1.5">
                    {d.moh_review_status && (
                      <Badge tone={MOH_REVIEW_TONE[d.moh_review_status] || "muted"}>
                        {(d.moh_review_status_label || d.moh_review_status).replace(/_/g, " ")}
                      </Badge>
                    )}
                    <Badge tone={TONE[d.status] || "muted"}>{d.status}</Badge>
                  </div>
                </div>
                {d.moh_decision_note && (
                  <p className="mt-2 text-xs text-muted italic">MoH note: {d.moh_decision_note}</p>
                )}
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
        )
      )}

      {view === "living" && (
        loading ? (
          <Card><LoadingBlock /></Card>
        ) : sortedApplications.length === 0 ? (
          <Card className="text-center">
            <p className="text-muted">{t("living_donors_empty")}</p>
            <div className="mt-3">
              <Button to="/app/donors/new"><Icon.Plus /> {t("living_donors_register")}</Button>
            </div>
          </Card>
        ) : (
          <div className="grid md:grid-cols-2 gap-4">
            {sortedApplications.map((a) => (
              <LivingApplicationCard key={a.id} app={a} />
            ))}
          </div>
        )
      )}
    </div>
  );
}

function LivingApplicationCard({ app: a }) {
  const donorName = a.donor_patient_detail?.full_name_en || `Patient #${a.donor_patient}`;
  const recipient = a.intended_recipient_detail?.full_name_en || a.intended_recipient_name;
  const total = a.workup_total || 0;
  const done = a.workup_completed || 0;

  return (
    <Card>
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="display text-lg font-semibold">{donorName}</p>
          <p className="text-xs text-muted">{a.kind_label || a.kind}</p>
        </div>
        <Badge tone={APP_STATUS_TONE[a.status] || "muted"}>
          {(a.status_label || a.status || "").replace(/_/g, " ")}
        </Badge>
      </div>

      <div className="mt-3 text-sm space-y-1">
        {recipient && (
          <p>
            <span className="text-muted">Recipient:</span>{" "}
            <span className="font-medium">{recipient}</span>
            {a.relationship_to_recipient && (
              <span className="text-muted"> ({a.relationship_to_recipient})</span>
            )}
          </p>
        )}
        {(a.organs_offered || []).length > 0 && (
          <p>
            <span className="text-muted">Organs:</span>{" "}
            {(a.organs_offered || []).map(organLabel).join(", ")}
          </p>
        )}
        {total > 0 && (
          <p className="text-muted">Workup: {done}/{total} complete</p>
        )}
        {a.jcotd_approval_number && (
          <p><span className="text-muted">JCOTD approval:</span> {a.jcotd_approval_number}</p>
        )}
        {a.moh_decision_note && (
          <p className="text-muted italic">MoH note: {a.moh_decision_note}</p>
        )}
      </div>

      <p className="mt-3 text-[0.7rem] text-muted">
        Registered {fmtDateTime(a.created_at)}
        {a.submitted_by_name ? ` · by ${a.submitted_by_name}` : ""}
      </p>
    </Card>
  );
}

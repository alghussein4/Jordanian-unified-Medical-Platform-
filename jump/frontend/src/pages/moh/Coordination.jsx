import { useEffect, useMemo, useState } from "react";
import { api } from "../../lib/api";
import { Card, Badge, Button, PageHeader, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtDateTime, organLabel } from "../../lib/format";
import { formatHMS, severityFor, useCountdown } from "../../lib/countdown";
import AllocationPanel from "./AllocationPanel";

const TONE = {
  proposed: "info",
  awaiting_moh: "warning",
  awaiting_family: "warning",
  approved: "success",
  connected: "success",
  expired: "danger",
  cancelled: "muted",
};

const TABS = [
  { key: "active", label: "coord_active" },
  { key: "pending", label: "coord_pending" },
  { key: "donors", label: "coord_donors" },
  { key: "history", label: "coord_history" },
  { key: "living", label: "coord_living" },
  { key: "kidney_alloc", label: "coord_kidney_alloc" },
  { key: "liver_alloc", label: "coord_liver_alloc" },
];

const DONOR_REVIEW_TONE = {
  awaiting_moh: "warning",
  moh_approved: "success",
  moh_rejected: "danger",
};

const PROFILE_TONE = {
  pending: "warning",
  approved: "success",
  rejected: "danger",
};

export default function Coordination() {
  const { t } = useT();
  const [matches, setMatches] = useState([]);
  const [livingApps, setLivingApps] = useState([]);
  const [donors, setDonors] = useState([]);
  const [profiles, setProfiles] = useState([]);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState("active");
  const [working, setWorking] = useState({});

  async function load() {
    const [m, l, d, p] = await Promise.all([
      api.get("/coordination/matches/"),
      api.get("/coordination/living-donors/").catch(() => ({ data: [] })),
      api.get("/coordination/donors/").catch(() => ({ data: [] })),
      api.get("/coordination/living-donor-profiles/").catch(() => ({ data: [] })),
    ]);
    setMatches(m.data);
    setLivingApps(Array.isArray(l.data) ? l.data : l.data.results || []);
    setDonors(Array.isArray(d.data) ? d.data : d.data.results || []);
    setProfiles(Array.isArray(p.data) ? p.data : p.data.results || []);
  }

  async function decideDonor(donor, decision) {
    const note = decision === "reject"
      ? prompt("Reason for rejection? (optional)") || ""
      : prompt("Approval note? (optional)") || "";
    setWorking((w) => ({ ...w, [`D${donor.id}`]: decision }));
    try {
      await api.post(`/coordination/donors/${donor.id}/${decision}/`, { moh_decision_note: note });
      await load();
    } catch (e) {
      alert(e?.response?.data?.detail || "Could not update donor.");
    } finally {
      setWorking((w) => ({ ...w, [`D${donor.id}`]: null }));
    }
  }

  async function decideProfile(p, decision) {
    setWorking((w) => ({ ...w, [`P${p.id}`]: decision }));
    try {
      await api.patch(`/coordination/living-donor-profiles/${p.id}/`, { status: decision });
      await load();
    } catch (e) {
      alert(e?.response?.data?.detail || "Could not update profile.");
    } finally {
      setWorking((w) => ({ ...w, [`P${p.id}`]: null }));
    }
  }

  useEffect(() => { load().finally(()=>setLoading(false)); }, []);

  async function decideLiving(app, decision) {
    const note = decision === "moh_rejected"
      ? prompt("Reason for rejection? (optional)") || ""
      : prompt("Approval note? (optional)") || "";
    setWorking((w) => ({ ...w, [`L${app.id}`]: decision }));
    try {
      await api.patch(`/coordination/living-donors/${app.id}/`, {
        status: decision,
        moh_decision_note: note,
      });
      await load();
    } catch (e) {
      alert(e?.response?.data?.detail || "Could not update application.");
    } finally {
      setWorking((w) => ({ ...w, [`L${app.id}`]: null }));
    }
  }

  const filtered = useMemo(() => {
    if (tab === "pending") return matches.filter((m) => m.status === "awaiting_moh");
    if (tab === "history") return matches.filter((m) => ["connected","expired","cancelled"].includes(m.status));
    return matches.filter((m) => ["proposed","awaiting_moh","awaiting_family","approved"].includes(m.status));
  }, [matches, tab]);

  async function approve(m) {
    setWorking((w) => ({ ...w, [m.id]: "approve" }));
    try {
      await api.post(`/coordination/matches/${m.id}/approve/`);
      await load();
    } finally {
      setWorking((w) => ({ ...w, [m.id]: null }));
    }
  }

  async function connect(m) {
    setWorking((w) => ({ ...w, [m.id]: "connect" }));
    try {
      await api.post(`/coordination/matches/${m.id}/connect/`);
      await load();
    } finally {
      setWorking((w) => ({ ...w, [m.id]: null }));
    }
  }

  return (
    <div>
      <PageHeader
        title={t("nav_coordination")}
        subtitle="Live nationwide match queue with cold-ischemia clocks. Approve, connect, audit."
      />

      <div className="flex flex-wrap gap-2 mb-4">
        {TABS.map((tb) => {
          const count = tb.key === "active" ? matches.filter((m)=>["proposed","awaiting_moh","awaiting_family","approved"].includes(m.status)).length
                      : tb.key === "pending" ? matches.filter((m)=>m.status==="awaiting_moh").length
                      : tb.key === "donors" ? donors.filter((d)=>d.moh_review_status==="awaiting_moh").length + profiles.filter((p)=>p.status==="pending").length
                      : tb.key === "living" ? livingApps.filter((a)=>a.status === "submitted_to_moh").length
                      : tb.key === "history" ? matches.filter((m)=>["connected","expired","cancelled"].includes(m.status)).length
                      : null;
          return (
            <button key={tb.key} onClick={()=>setTab(tb.key)}
              className={`rounded-full border px-4 py-2 text-sm transition flex items-center gap-2 ${tab===tb.key ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]" : "border-border hover:bg-elevated"}`}
            >
              {t(tb.label)} {count != null && <Badge tone={tab===tb.key ? "info" : "muted"}>{count}</Badge>}
            </button>
          );
        })}
      </div>

      {tab === "kidney_alloc" ? (
        <AllocationPanel organ="kidney" />
      ) : tab === "liver_alloc" ? (
        <AllocationPanel organ="liver" />
      ) : loading ? <Card><LoadingBlock /></Card> : tab === "donors" ? (
        <DonorReviewList donors={donors} profiles={profiles} decideDonor={decideDonor} decideProfile={decideProfile} working={working} />
      ) : tab === "living" ? (
        <LivingDonorList apps={livingApps} decide={decideLiving} working={working} />
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
          {filtered.map((m) => (
            <MatchCard key={m.id} m={m} approve={approve} connect={connect} working={working[m.id]} />
          ))}
          {filtered.length === 0 && (
            <Card className="xl:col-span-2 text-center">
              <p className="text-muted">No matches in this view.</p>
            </Card>
          )}
        </div>
      )}
    </div>
  );
}

function LivingDonorList({ apps, decide, working }) {
  const pending = apps.filter((a) => a.status === "submitted_to_moh");
  const others = apps.filter((a) => a.status !== "submitted_to_moh");
  return (
    <div className="space-y-6">
      <section>
        <h3 className="font-semibold mb-3">Awaiting MoH decision <Badge tone="warning" className="ml-2">{pending.length}</Badge></h3>
        {pending.length === 0 ? (
          <Card className="text-center"><p className="text-muted text-sm">No applications awaiting decision.</p></Card>
        ) : (
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            {pending.map((a) => <LivingDonorCard key={a.id} a={a} decide={decide} working={working[`L${a.id}`]} />)}
          </div>
        )}
      </section>
      {others.length > 0 && (
        <section>
          <h3 className="font-semibold mb-3">All applications <Badge tone="muted" className="ml-2">{others.length}</Badge></h3>
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            {others.map((a) => <LivingDonorCard key={a.id} a={a} decide={decide} working={working[`L${a.id}`]} compact />)}
          </div>
        </section>
      )}
    </div>
  );
}

function LivingDonorCard({ a, decide, working, compact = false }) {
  const tone = a.status === "moh_approved" ? "success"
             : a.status === "moh_rejected" || a.status === "withdrawn" ? "danger"
             : a.status === "submitted_to_moh" ? "warning"
             : "info";
  const donor = a.donor_patient_detail || {};
  const recipient = a.intended_recipient_detail;
  // Round 4 Patch A: directed donors may name a recipient that's not yet a
  // Patient record, so fall back to the free-text intended_recipient_name.
  const recipientName = recipient?.full_name_en || a.intended_recipient_name || "";
  const total = a.workup_total ?? (a.workup_items || []).length;
  const completed = a.workup_completed ?? (a.workup_items || []).filter((w) => w.status === "completed").length;
  return (
    <Card>
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs uppercase tracking-widest text-muted">Application #{a.id}</p>
          <p className="display text-xl font-bold">{donor.full_name_en || `Donor #${a.donor_patient}`}</p>
          <p className="text-xs text-muted">{a.kind_label || a.kind} · {(a.organs_offered || []).join(", ")}</p>
        </div>
        <Badge tone={tone}>{(a.status_label || a.status).replace(/_/g, " ")}</Badge>
      </div>
      {recipientName && (
        <p className="text-sm mt-3"><span className="text-muted">Recipient:</span> {recipientName} {a.relationship_to_recipient ? `(${a.relationship_to_recipient})` : ""}{!recipient && a.intended_recipient_name ? <span className="text-xs text-muted ml-1">(not yet linked)</span> : ""}</p>
      )}
      {!compact && (
        <p className="text-sm text-muted mt-2">Workup: <b className="text-text">{completed}/{total}</b> completed</p>
      )}
      {a.moh_decision_note && (
        <p className="text-xs text-muted mt-2 italic">Note: {a.moh_decision_note}</p>
      )}
      {a.status === "submitted_to_moh" && (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button onClick={() => decide(a, "moh_approved")} disabled={!!working}>
            {working === "moh_approved" ? "Approving…" : <><Icon.Check /> Approve</>}
          </Button>
          <Button variant="danger" onClick={() => decide(a, "moh_rejected")} disabled={!!working}>
            {working === "moh_rejected" ? "Rejecting…" : "Reject"}
          </Button>
        </div>
      )}
    </Card>
  );
}

function DonorReviewList({ donors, profiles, decideDonor, decideProfile, working }) {
  const awaiting = donors.filter((d) => d.moh_review_status === "awaiting_moh");
  const decided = donors.filter((d) => d.moh_review_status && d.moh_review_status !== "awaiting_moh");
  const pendingProfiles = profiles.filter((p) => p.status === "pending");
  return (
    <div className="space-y-6">
      <section>
        <h3 className="font-semibold mb-3">Deceased donors awaiting MoH <Badge tone="warning" className="ml-2">{awaiting.length}</Badge></h3>
        {awaiting.length === 0 ? (
          <Card className="text-center"><p className="text-muted text-sm">No deceased donors awaiting review.</p></Card>
        ) : (
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            {awaiting.map((d) => <DonorReviewCard key={d.id} d={d} decide={decideDonor} working={working[`D${d.id}`]} />)}
          </div>
        )}
      </section>
      <section>
        <h3 className="font-semibold mb-3">Living donors awaiting MoH <Badge tone="warning" className="ml-2">{pendingProfiles.length}</Badge></h3>
        {pendingProfiles.length === 0 ? (
          <Card className="text-center"><p className="text-muted text-sm">No living-donor profiles awaiting review.</p></Card>
        ) : (
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            {pendingProfiles.map((p) => <ProfileReviewCard key={p.id} p={p} decide={decideProfile} working={working[`P${p.id}`]} />)}
          </div>
        )}
      </section>
      {decided.length > 0 && (
        <section>
          <h3 className="font-semibold mb-3">Reviewed deceased donors <Badge tone="muted" className="ml-2">{decided.length}</Badge></h3>
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            {decided.slice(0, 8).map((d) => <DonorReviewCard key={d.id} d={d} decide={decideDonor} working={working[`D${d.id}`]} compact />)}
          </div>
        </section>
      )}
    </div>
  );
}

function DonorReviewCard({ d, decide, working, compact = false }) {
  const tone = DONOR_REVIEW_TONE[d.moh_review_status] || "muted";
  const name = d.full_name || d.patient?.full_name_en || `Donor #${d.id}`;
  return (
    <Card>
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs uppercase tracking-widest text-muted">Donor #{d.id}</p>
          <p className="display text-xl font-bold">{name}</p>
          <p className="text-xs text-muted">{(d.kind || "").replace(/_/g, " ")} · {(d.organs_pledged || []).map(organLabel).join(", ")}</p>
        </div>
        <Badge tone={tone}>{(d.moh_review_status_label || d.moh_review_status || "").replace(/_/g, " ")}</Badge>
      </div>
      <p className="text-sm mt-3"><span className="text-muted">Hospital:</span> {d.registering_hospital_name || "—"} · <span className="text-muted">Blood:</span> {d.blood_type || "—"}</p>
      <p className="text-xs text-muted mt-1">Registered {fmtDateTime(d.registered_at)}</p>
      {d.moh_decision_note && <p className="text-xs text-muted mt-2 italic">Note: {d.moh_decision_note}</p>}
      {!compact && d.moh_review_status === "awaiting_moh" && (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button onClick={() => decide(d, "approve")} disabled={!!working}>
            {working === "approve" ? "Approving…" : <><Icon.Check /> Approve</>}
          </Button>
          <Button variant="danger" onClick={() => decide(d, "reject")} disabled={!!working}>
            {working === "reject" ? "Rejecting…" : "Reject"}
          </Button>
        </div>
      )}
    </Card>
  );
}

function ProfileReviewCard({ p, decide, working }) {
  const tone = PROFILE_TONE[p.status] || "muted";
  const name = p.patient_detail?.full_name_en || `Patient #${p.patient}`;
  return (
    <Card>
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs uppercase tracking-widest text-muted">Living donor #{p.id}</p>
          <p className="display text-xl font-bold">{name}</p>
          <p className="text-xs text-muted">{p.organ_offered_label || p.organ_offered} · {p.hospital_name || "—"}</p>
        </div>
        <Badge tone={tone}>{(p.status_label || p.status || "").replace(/_/g, " ")}</Badge>
      </div>
      <p className="text-sm mt-3"><span className="text-muted">Recipient:</span> {p.recipient_name} {p.recipient_relationship ? `(${p.recipient_relationship})` : ""}</p>
      <p className="text-xs text-muted mt-1">Registered {fmtDateTime(p.created_at)}</p>
      {p.status === "pending" && (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button onClick={() => decide(p, "approved")} disabled={!!working}>
            {working === "approved" ? "Approving…" : <><Icon.Check /> Approve</>}
          </Button>
          <Button variant="danger" onClick={() => decide(p, "rejected")} disabled={!!working}>
            {working === "rejected" ? "Rejecting…" : "Reject"}
          </Button>
        </div>
      )}
    </Card>
  );
}

function MatchCard({ m, approve, connect, working }) {
  const remaining = useCountdown(m.time_remaining_seconds);
  const sev = severityFor(remaining, m.cold_ischemia_window_seconds);

  return (
    <Card className="relative overflow-hidden">
      <div className={`absolute inset-x-0 top-0 h-1 bg-[var(--color-${sev === "critical" ? "critical" : sev === "danger" ? "danger" : sev === "warning" ? "warning" : "success"})]`} />
      <div className="flex items-start justify-between">
        <div>
          <p className="text-xs uppercase tracking-widest text-muted">Match #{m.id}</p>
          <p className="display text-2xl font-bold mt-1">{organLabel(m.organ)}</p>
          <p className="text-xs text-muted mt-1">Created {fmtDateTime(m.created_at)}</p>
        </div>
        <Badge tone={TONE[m.status] || "muted"}>{m.status_label || m.status.replace("_"," ")}</Badge>
      </div>

      <div className="grid grid-cols-2 gap-3 mt-4">
        <Mini label="Donor">
          <p className="font-semibold">{m.donor?.patient?.full_name_en || `Donor #${m.donor?.id}`}</p>
          <p className="text-xs text-muted">{m.donor?.kind} · {m.donor?.registering_hospital_name || "—"}</p>
        </Mini>
        <Mini label="Recipient">
          <p className="font-semibold">{m.waiting_list_entry?.recipient?.full_name_en || "—"}</p>
          <p className="text-xs text-muted">{m.waiting_list_entry?.hospital_name} · {m.waiting_list_entry?.urgency}</p>
        </Mini>
      </div>

      <div className="mt-4 flex items-end justify-between">
        <div>
          <p className="text-xs uppercase tracking-widest text-muted">Cold ischemia remaining</p>
          <p className={`mono text-3xl font-semibold mt-1 ${sev === "critical" ? "text-[var(--color-critical)]" : sev === "danger" ? "text-[var(--color-danger)]" : sev === "warning" ? "text-[var(--color-warning)]" : "text-[var(--color-success)]"}`}>
            {formatHMS(remaining)}
          </p>
        </div>
        <div className="text-right">
          <p className="text-xs uppercase tracking-widest text-muted">Compatibility</p>
          <p className="display text-2xl font-bold">{(m.compatibility_score * 100).toFixed(0)}%</p>
        </div>
      </div>

      <ProgressBar pct={Math.max(0, Math.min(100, (remaining / Math.max(1, m.cold_ischemia_window_seconds)) * 100))} sev={sev} />

      <Readiness r={m.readiness} />

      <div className="mt-4 flex flex-wrap gap-2">
        {m.status === "awaiting_moh" && (
          <Button onClick={() => approve(m)} disabled={!!working}>
            {working === "approve" ? "Approving…" : <><Icon.Check /> Approve match</>}
          </Button>
        )}
        {m.status === "approved" && (
          <Button variant="success" onClick={() => connect(m)} disabled={!!working}>
            {working === "connect" ? "Connecting…" : <><Icon.ArrowRight /> Connect parties</>}
          </Button>
        )}
      </div>
    </Card>
  );
}

function Mini({ label, children }) {
  return (
    <div className="rounded-xl border border-border p-3">
      <p className="text-[0.6rem] uppercase tracking-widest text-muted">{label}</p>
      <div className="mt-1">{children}</div>
    </div>
  );
}

function ProgressBar({ pct, sev }) {
  const color = sev === "critical" ? "var(--color-critical)" : sev === "danger" ? "var(--color-danger)" : sev === "warning" ? "var(--color-warning)" : "var(--color-success)";
  return (
    <div className="mt-3 h-2 rounded-full bg-elevated overflow-hidden">
      <div className="h-full" style={{ width: `${pct}%`, background: color }} />
    </div>
  );
}

function Readiness({ r }) {
  if (!r) return null;
  const items = [
    ["Blood supply", r.blood_supply_ok],
    ["ICU bed", r.icu_bed_ok],
    ["Surgical team", r.surgical_team_ok],
    ["Recipient prepped", r.recipient_prepped_ok],
  ];
  return (
    <div className="mt-4 grid grid-cols-2 sm:grid-cols-4 gap-2">
      {items.map(([k, v]) => (
        <div key={k} className={`rounded-lg border px-3 py-2 text-xs ${v ? "border-[color-mix(in_oklch,var(--color-success)_30%,transparent)] text-[var(--color-success)]" : "border-[color-mix(in_oklch,var(--color-warning)_30%,transparent)] text-[var(--color-warning)]"}`}>
          <span className="font-semibold">{v ? "✓" : "○"}</span> {k}
        </div>
      ))}
    </div>
  );
}

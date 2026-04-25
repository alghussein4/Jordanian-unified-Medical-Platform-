import { useEffect, useMemo, useState } from "react";
import { api } from "../../lib/api";
import { Card, Badge, Button, PageHeader, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtDateTime, organLabel } from "../../lib/format";
import { formatHMS, severityFor, useCountdown } from "../../lib/countdown";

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
  { key: "history", label: "coord_history" },
];

export default function Coordination() {
  const { t } = useT();
  const [matches, setMatches] = useState([]);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState("active");
  const [working, setWorking] = useState({});

  async function load() {
    const { data } = await api.get("/coordination/matches/");
    setMatches(data);
  }

  useEffect(() => { load().finally(()=>setLoading(false)); }, []);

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
                      : matches.filter((m)=>["connected","expired","cancelled"].includes(m.status)).length;
          return (
            <button key={tb.key} onClick={()=>setTab(tb.key)}
              className={`rounded-full border px-4 py-2 text-sm transition flex items-center gap-2 ${tab===tb.key ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]" : "border-border hover:bg-elevated"}`}
            >
              {t(tb.label)} <Badge tone={tab===tb.key ? "info" : "muted"}>{count}</Badge>
            </button>
          );
        })}
      </div>

      {loading ? <Card><LoadingBlock /></Card> : (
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
        <Badge tone={TONE[m.status] || "muted"}>{m.status.replace("_"," ")}</Badge>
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

import { useEffect, useMemo, useState } from "react";
import { api } from "../../lib/api";
import { Card, Badge, Button, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { fmtDateTime } from "../../lib/format";

/**
 * Clinical-score allocation panel for the MoH coordination dashboard.
 *
 * Two modes:
 *   1. Standing waitlist  — donor-independent, ranked by EPTS (kidney) or
 *      MELD-Na/PELD (liver). Loaded from
 *      GET /coordination/waitlist/{kidney|liver}/.
 *   2. Donor-specific run — when a donor is selected from the picker,
 *      loads GET /coordination/allocation/{kidney|liver}/<donor_id>/.
 *      Returns the full ranked list including ABO-incompatible
 *      candidates (with score 0 + reason) so the reviewer can see
 *      every exclusion explicitly.
 */
export default function AllocationPanel({ organ }) {
  const [donors, setDonors] = useState([]);
  const [selectedDonor, setSelectedDonor] = useState("");
  const [waitlist, setWaitlist] = useState(null);
  const [allocation, setAllocation] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // Load both the standing waitlist for this organ and the donor list
  // (filtered to deceased donors that pledged this organ).
  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    setAllocation(null);
    setSelectedDonor("");
    Promise.all([
      api.get(`/coordination/waitlist/${organ}/`),
      api.get(`/coordination/donors/`),
    ])
      .then(([w, d]) => {
        if (cancelled) return;
        setWaitlist(w.data);
        const all = Array.isArray(d.data) ? d.data : d.data.results || [];
        const eligible = all.filter((don) =>
          (don.organs_pledged || []).includes(organ) &&
          (don.kind || "").startsWith("deceased"),
        );
        setDonors(eligible);
      })
      .catch((e) => setError(e?.response?.data?.detail || "Could not load."))
      .finally(() => !cancelled && setLoading(false));
    return () => { cancelled = true; };
  }, [organ]);

  async function runForDonor(donorId) {
    if (!donorId) {
      setAllocation(null);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const r = await api.get(`/coordination/allocation/${organ}/${donorId}/`);
      setAllocation(r.data);
    } catch (e) {
      setError(e?.response?.data?.detail || "Allocation run failed.");
    } finally {
      setLoading(false);
    }
  }

  const subtitle = organ === "kidney"
    ? "Ranked by KAS-style score: KDPI-EPTS longevity match, HLA mismatch, CPRA priority, urgency bonus. ABO-incompatible candidates appear with score 0."
    : "Ranked by MELD-Na (adults) / PELD (paediatric). Status 1A overrides to top priority. HCC exception points additive.";

  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-xs uppercase tracking-widest text-muted">
              {organ === "kidney" ? "Kidney Allocation System" : "Liver Allocation (MELD-Na / PELD)"}
            </p>
            <p className="text-sm text-muted mt-1 max-w-2xl">{subtitle}</p>
          </div>
          <div className="flex items-center gap-2">
            <label className="text-xs text-muted">Run against donor:</label>
            <select
              value={selectedDonor}
              onChange={(e) => {
                setSelectedDonor(e.target.value);
                runForDonor(e.target.value);
              }}
              className="rounded-lg border border-border bg-surface px-3 py-2 text-sm"
            >
              <option value="">— Standing waitlist —</option>
              {donors.map((d) => (
                <option key={d.id} value={d.id}>
                  Donor #{d.id} · {d.patient?.full_name_en || "—"} · {d.patient?.blood_type || "?"}
                </option>
              ))}
            </select>
          </div>
        </div>
      </Card>

      {error && (
        <Card><p className="text-sm text-[var(--color-danger)]">{error}</p></Card>
      )}

      {loading ? (
        <Card><LoadingBlock /></Card>
      ) : allocation ? (
        <DonorAllocationView data={allocation} organ={organ} />
      ) : waitlist ? (
        <StandingWaitlistView data={waitlist} organ={organ} />
      ) : null}
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// Donor-specific allocation: KDPI/donor summary + ranked candidates
// ──────────────────────────────────────────────────────────────────────

function DonorAllocationView({ data, organ }) {
  const { donor, kdpi, candidates } = data;
  return (
    <>
      <Card>
        <p className="text-xs uppercase tracking-widest text-muted">Donor</p>
        <div className="flex flex-wrap items-end justify-between gap-3 mt-2">
          <div>
            <p className="display text-2xl font-bold">{donor.name || `Donor #${donor.id}`}</p>
            <p className="text-xs text-muted mt-1">
              {donor.kind.replace(/_/g, " ")}{donor.is_dcd ? " · DCD" : ""}
              {donor.age != null && <> · age {donor.age}</>}
              {donor.blood_type && <> · blood {donor.blood_type}</>}
              {donor.registering_hospital && <> · {donor.registering_hospital}</>}
            </p>
            <p className="text-xs text-muted mt-1">
              Organs pledged: {(donor.organs_pledged || []).join(", ") || "—"}
            </p>
          </div>
          {organ === "kidney" && kdpi && (
            <div className="text-right">
              <p className="text-xs uppercase tracking-widest text-muted">KDPI</p>
              <p className={`display text-3xl font-bold ${kdpiTone(kdpi.kdpi)}`}>
                {kdpi.kdpi}%
              </p>
              <p className="text-[0.65rem] text-muted">KDRI<sub>rao</sub> {kdpi.kdri_rao}</p>
              {(kdpi.missing_fields || []).length > 0 && (
                <p className="text-[0.65rem] text-[var(--color-warning)] mt-1">
                  missing: {kdpi.missing_fields.join(", ")}
                </p>
              )}
            </div>
          )}
        </div>
      </Card>

      <RankedList
        candidates={candidates}
        organ={organ}
        empty="No recipients on this organ's waitlist."
        mode="donor"
      />
    </>
  );
}

// ──────────────────────────────────────────────────────────────────────
// Standing waitlist (donor-independent)
// ──────────────────────────────────────────────────────────────────────

function StandingWaitlistView({ data, organ }) {
  return (
    <RankedList
      candidates={data.candidates || []}
      organ={organ}
      empty="No recipients currently waiting for this organ."
      mode="waitlist"
    />
  );
}

// ──────────────────────────────────────────────────────────────────────
// Shared ranked-list renderer with expandable score breakdown
// ──────────────────────────────────────────────────────────────────────

function RankedList({ candidates, organ, empty, mode }) {
  const [openId, setOpenId] = useState(null);

  if (!candidates || candidates.length === 0) {
    return <Card className="text-center"><p className="text-muted text-sm">{empty}</p></Card>;
  }

  return (
    <div className="space-y-2">
      {candidates.map((c, idx) => {
        const isOpen = openId === c.waiting_list_entry_id;
        return (
          <Card key={c.waiting_list_entry_id} className="!p-0 overflow-hidden">
            <button
              onClick={() => setOpenId(isOpen ? null : c.waiting_list_entry_id)}
              className="w-full text-left px-4 py-3 flex items-center gap-4 hover:bg-elevated transition"
            >
              <div className={`w-10 h-10 rounded-full flex items-center justify-center font-bold text-sm shrink-0 ${rankTone(idx, c)}`}>
                {idx + 1}
              </div>
              <div className="flex-1 min-w-0">
                <p className="font-semibold truncate">{c.recipient_name || "—"}</p>
                <p className="text-xs text-muted truncate">
                  {c.recipient_blood_type || "?"}
                  {c.recipient_age != null && <> · age {c.recipient_age}</>}
                  {c.hospital && <> · {c.hospital}</>}
                  {c.listed_at && <> · listed {fmtDateTime(c.listed_at).split(",")[0]}</>}
                </p>
              </div>
              <div className="hidden sm:flex flex-col items-end shrink-0 mr-1">
                <UrgencyBadge level={c.urgency} />
              </div>
              <div className="text-right shrink-0">
                {primaryMetric(c, organ, mode)}
              </div>
              <Icon.ChevronDown className={`shrink-0 transition ${isOpen ? "rotate-180" : ""}`} />
            </button>
            {isOpen && (
              <div className="border-t border-border bg-elevated/40 px-4 py-4">
                {organ === "kidney"
                  ? <KidneyBreakdown c={c} mode={mode} />
                  : <LiverBreakdown c={c} />}
              </div>
            )}
          </Card>
        );
      })}
    </div>
  );
}

function KidneyBreakdown({ c, mode }) {
  const pair = c.pair;
  const epts = c.epts || {};
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-sm">
      <Section title="Recipient — EPTS">
        <Row k="EPTS percentile" v={`${epts.epts}%`} />
        <Row k="Raw EPTS" v={epts.raw} />
        <Row k="Years on dialysis" v={epts.years_on_dialysis} />
        {epts.components && Object.entries(epts.components).map(([k, v]) => (
          <Row key={k} k={k.replace(/_/g, " ")} v={v} faded />
        ))}
        {(epts.missing_fields || []).length > 0 && (
          <p className="text-xs text-[var(--color-warning)] mt-1">missing: {epts.missing_fields.join(", ")}</p>
        )}
        <Row k="CPRA" v={c.cpra != null ? `${c.cpra}%` : "—"} />
      </Section>

      {mode === "donor" && pair && (
        <Section title="Donor ↔ recipient pair">
          {!pair.abo_compatible ? (
            <p className="text-[var(--color-danger)] text-sm">{pair.reason}</p>
          ) : (
            <>
              <Row k="Longevity match (KDPI vs EPTS)" v={pair.longevity_match} />
              <Row k="HLA score" v={pair.hla_score} />
              <Row
                k="HLA mismatches"
                v={`A:${pair.hla_mismatches?.A} B:${pair.hla_mismatches?.B} DR:${pair.hla_mismatches?.DR} (total ${pair.hla_mismatches?.total})`}
              />
              <Row k="CPRA priority bonus" v={pair.cpra_priority_points} />
              <Row k="KDPI quality floor" v={pair.kdpi_quality_floor} />
              <Row k="EPTS survival floor" v={pair.epts_survival_floor} />
              <Row k="Urgency bonus" v={c.urgency_bonus ?? 0} />
            </>
          )}
        </Section>
      )}
    </div>
  );
}

function LiverBreakdown({ c }) {
  const pr = c.priority || {};
  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-sm">
      <Section title={pr.tier === "peld" ? "Recipient — PELD" : "Recipient — MELD-Na"}>
        {!pr.abo_compatible ? (
          <p className="text-[var(--color-danger)] text-sm">{pr.reason}</p>
        ) : pr.tier === "status_1a" ? (
          <p className="text-[var(--color-critical)] font-semibold">{pr.reason}</p>
        ) : pr.tier === "peld" ? (
          <>
            <Row k="PELD score" v={pr.peld} />
            <Row k="Exception points" v={pr.exception_points || 0} />
            <Row k="Effective priority (capped 40)" v={pr.raw_priority} />
            {pr.peld_components && Object.entries(pr.peld_components).map(([k, v]) => (
              <Row key={k} k={k.replace(/_/g, " ")} v={v} faded />
            ))}
            {(pr.missing_fields || []).length > 0 && (
              <p className="text-xs text-[var(--color-warning)] mt-1">missing: {pr.missing_fields.join(", ")}</p>
            )}
          </>
        ) : (
          <>
            <Row k="MELD-Na" v={pr.meld_na} />
            <Row k="MELD (pre-sodium)" v={pr.meld_pre_sodium} />
            <Row k="Exception points" v={pr.exception_points || 0} />
            <Row k="Effective priority (capped 40)" v={pr.raw_priority} />
            {pr.on_dialysis && <Row k="Dialysis override" v="Cr forced to 4.0" />}
            {pr.meld_components && Object.entries(pr.meld_components).map(([k, v]) => (
              <Row key={k} k={k.replace(/_/g, " ")} v={v} faded />
            ))}
            {(pr.missing_fields || []).length > 0 && (
              <p className="text-xs text-[var(--color-warning)] mt-1">missing: {pr.missing_fields.join(", ")}</p>
            )}
          </>
        )}
      </Section>
      <Section title="Listing context">
        <Row k="Hospital" v={c.hospital || "—"} />
        <Row k="Urgency tag" v={c.urgency || "—"} />
        <Row k="Listed" v={c.listed_at ? fmtDateTime(c.listed_at) : "—"} />
        <Row k="Labs updated" v={c.labs_updated_at ? fmtDateTime(c.labs_updated_at) : "—"} />
        <Row k="Recipient blood" v={c.recipient_blood_type || "—"} />
      </Section>
    </div>
  );
}

// ──────────────────────────────────────────────────────────────────────
// Small presentational helpers
// ──────────────────────────────────────────────────────────────────────

function Section({ title, children }) {
  return (
    <div className="rounded-xl border border-border p-3">
      <p className="text-[0.6rem] uppercase tracking-widest text-muted mb-2">{title}</p>
      <div className="space-y-1">{children}</div>
    </div>
  );
}

function Row({ k, v, faded = false }) {
  return (
    <div className="flex items-baseline justify-between gap-2 text-sm">
      <span className={`${faded ? "text-muted text-xs" : "text-muted"}`}>{k}</span>
      <span className={`mono ${faded ? "text-xs text-muted" : "font-semibold"}`}>
        {typeof v === "number" ? Number(v).toFixed(2).replace(/\.00$/, "") : v ?? "—"}
      </span>
    </div>
  );
}

/**
 * Render the right-side primary metric for a candidate row.
 *  - In donor-pair mode we show the composite pair score (0–100).
 *  - In standing-waitlist mode the backend doesn't return a pair score
 *    (no donor to pair against), so we show the organ's clinical
 *    metric instead: EPTS for kidney, MELD-Na/PELD/Status-1A for liver.
 */
function primaryMetric(c, organ, mode) {
  if (mode === "donor") {
    return (
      <>
        <p className={`display text-2xl font-bold ${scoreTone(c.score)}`}>
          {(c.score ?? 0).toFixed(1)}
        </p>
        <p className="text-[0.6rem] uppercase tracking-widest text-muted">score</p>
      </>
    );
  }
  if (organ === "kidney") {
    const epts = c.epts?.epts;
    return (
      <>
        <p className={`display text-2xl font-bold ${eptsTone(epts)}`}>
          {epts != null ? `${epts}%` : "—"}
        </p>
        <p className="text-[0.6rem] uppercase tracking-widest text-muted">EPTS</p>
      </>
    );
  }
  // liver waitlist
  const pr = c.priority || {};
  if (pr.tier === "status_1a") {
    return (
      <>
        <p className="display text-2xl font-bold text-[var(--color-critical)]">1A</p>
        <p className="text-[0.6rem] uppercase tracking-widest text-muted">status</p>
      </>
    );
  }
  const isPeld = pr.tier === "peld";
  const val = pr.raw_priority ?? (isPeld ? pr.peld : pr.meld_na);
  return (
    <>
      <p className={`display text-2xl font-bold ${meldTone(val)}`}>
        {val != null ? val : "—"}
      </p>
      <p className="text-[0.6rem] uppercase tracking-widest text-muted">
        {isPeld ? "PELD" : "MELD-Na"}
      </p>
    </>
  );
}

function UrgencyBadge({ level }) {
  if (!level || level === "routine") return null;
  const tone = level === "critical" ? "danger" : "warning";
  return <Badge tone={tone} className="mt-1">{level}</Badge>;
}

function scoreTone(score) {
  if (score == null || score === 0) return "text-muted";
  if (score >= 70) return "text-[var(--color-success)]";
  if (score >= 40) return "text-[var(--color-warning)]";
  return "text-text";
}

function eptsTone(epts) {
  // Low EPTS = better expected survival = green.
  if (epts == null) return "text-muted";
  if (epts <= 20) return "text-[var(--color-success)]";
  if (epts <= 60) return "text-text";
  return "text-[var(--color-warning)]";
}

function meldTone(meld) {
  if (meld == null) return "text-muted";
  if (meld >= 30) return "text-[var(--color-danger)]";
  if (meld >= 20) return "text-[var(--color-warning)]";
  if (meld >= 11) return "text-text";
  return "text-muted";
}

function kdpiTone(kdpi) {
  // Low KDPI = high quality = green.
  if (kdpi <= 20) return "text-[var(--color-success)]";
  if (kdpi <= 60) return "text-text";
  if (kdpi <= 85) return "text-[var(--color-warning)]";
  return "text-[var(--color-danger)]";
}

function rankTone(idx, c) {
  if (!c.score || c.score === 0) return "bg-elevated text-muted";
  if (idx === 0) return "bg-[var(--color-success)] text-white";
  if (idx <= 2) return "bg-[var(--color-primary)] text-white";
  return "bg-elevated text-text";
}

import { useEffect, useState, useCallback } from "react";
import { api } from "../../lib/api";
import { useAuth } from "../../lib/auth";

const ACTION_COLORS = {
  "note.create":    "text-[var(--color-primary)]",
  "portal.register":"text-[var(--color-success)]",
  "portal.verify":  "text-[var(--color-success)]",
};

function actionColor(action) {
  if (action?.includes("create")) return "text-[var(--color-primary)]";
  if (action?.includes("delete")) return "text-[var(--color-danger)]";
  if (action?.includes("update") || action?.includes("approve")) return "text-[var(--color-warning,#d97706)]";
  return ACTION_COLORS[action] ?? "text-muted";
}

function ActionBadge({ action }) {
  return (
    <span className={`inline-block rounded-md px-2 py-0.5 text-[0.65rem] font-mono font-semibold
      bg-elevated border border-border ${actionColor(action)}`}>
      {action}
    </span>
  );
}

const ENTITY_LABELS = {
  ClinicalNote:     "Clinical Note",
  Patient:          "Patient",
  DonorRegistration:"Donor Registration",
  Donor:            "Donor",
  WaitingListEntry: "Waitlist Entry",
};

export default function ActivityLog() {
  useAuth();
  const [entries, setEntries]     = useState([]);
  const [loading, setLoading]     = useState(true);
  const [error, setError]         = useState("");
  const [filterAction, setFilterAction]   = useState("");
  const [filterEntity, setFilterEntity]   = useState("");

  const load = useCallback(() => {
    setLoading(true);
    const params = {};
    if (filterAction) params.action      = filterAction;
    if (filterEntity) params.entity_type = filterEntity;
    api.get("/history/", { params })
      .then(r => setEntries(r.data))
      .catch(e => setError(e?.response?.data?.detail ?? "Failed to load activity log."))
      .finally(() => setLoading(false));
  }, [filterAction, filterEntity]);

  useEffect(() => { load(); }, [load]);

  function fmt(ts) {
    if (!ts) return "—";
    const d = new Date(ts);
    return d.toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
  }

  return (
    <div className="p-6 md:p-8 space-y-6 max-w-6xl mx-auto">
      <div>
        <h1 className="display text-2xl font-bold">Activity Log</h1>
        <p className="text-muted text-sm mt-1">Audit trail of all platform actions.</p>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap gap-3">
        <select
          className="text-sm rounded-xl border border-border bg-surface px-3 py-2"
          value={filterEntity}
          onChange={e => setFilterEntity(e.target.value)}
        >
          <option value="">All entity types</option>
          {Object.entries(ENTITY_LABELS).map(([k, v]) => (
            <option key={k} value={k}>{v}</option>
          ))}
        </select>
        <input
          className="text-sm rounded-xl border border-border bg-surface px-3 py-2 min-w-[180px]"
          placeholder="Filter by action (e.g. note)"
          value={filterAction}
          onChange={e => setFilterAction(e.target.value)}
        />
        <button
          onClick={load}
          className="rounded-xl px-4 py-2 text-sm font-medium bg-[var(--color-primary)] text-[var(--color-primary-fg)] hover:opacity-90"
        >
          Apply
        </button>
        {(filterAction || filterEntity) && (
          <button
            onClick={() => { setFilterAction(""); setFilterEntity(""); }}
            className="rounded-xl px-4 py-2 text-sm font-medium border border-border hover:bg-elevated"
          >
            Clear
          </button>
        )}
      </div>

      {error && (
        <div className="rounded-2xl border border-[color-mix(in_oklch,var(--color-danger)_30%,transparent)]
          bg-[color-mix(in_oklch,var(--color-danger)_10%,var(--color-surface))]
          text-[var(--color-danger)] px-5 py-4 text-sm">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-muted text-sm text-center py-12">Loading activity log…</p>
      ) : entries.length === 0 ? (
        <p className="text-muted text-sm text-center py-12">No activity entries found.</p>
      ) : (
        <div className="rounded-2xl border border-border bg-surface overflow-hidden">
          <table className="w-full text-sm">
            <thead className="border-b border-border bg-elevated text-xs uppercase tracking-widest text-muted">
              <tr>
                <th className="px-4 py-3 text-left">Time</th>
                <th className="px-4 py-3 text-left">Actor</th>
                <th className="px-4 py-3 text-left">Action</th>
                <th className="px-4 py-3 text-left">Entity</th>
                <th className="px-4 py-3 text-left">ID</th>
                <th className="px-4 py-3 text-left">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {entries.map(e => (
                <tr key={e.id} className="hover:bg-elevated transition">
                  <td className="px-4 py-3 whitespace-nowrap text-muted mono text-[0.7rem]">
                    {fmt(e.occurred_at)}
                  </td>
                  <td className="px-4 py-3">
                    <p className="font-medium leading-none">{e.actor_name ?? "System"}</p>
                    <p className="text-[0.65rem] text-muted mt-0.5">{e.actor_role ?? ""}</p>
                  </td>
                  <td className="px-4 py-3">
                    <ActionBadge action={e.action} />
                  </td>
                  <td className="px-4 py-3 text-muted">
                    {ENTITY_LABELS[e.entity_type] ?? e.entity_type}
                  </td>
                  <td className="px-4 py-3 mono text-xs text-muted">#{e.entity_id}</td>
                  <td className="px-4 py-3 max-w-xs">
                    {Object.keys(e.after ?? {}).length > 0 && (
                      <details className="text-[0.65rem] text-muted">
                        <summary className="cursor-pointer hover:text-text">View</summary>
                        <pre className="mt-1 whitespace-pre-wrap break-all">
                          {JSON.stringify(e.after, null, 2)}
                        </pre>
                      </details>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

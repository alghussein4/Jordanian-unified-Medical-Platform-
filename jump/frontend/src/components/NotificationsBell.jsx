import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useT } from "../lib/i18n";

function BellIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
         strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      <path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
      <path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
    </svg>
  );
}

function relTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  const s = Math.floor((Date.now() - d.getTime()) / 1000);
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return d.toLocaleString();
}

const URGENT_TRIGGERS = new Set([
  "cold_ischemia_warning_20pct",
  "harvest_rejected",
  "living_donor_moh_rejected",
]);
const WARNING_TRIGGERS = new Set([
  "cold_ischemia_warning_50pct",
  "neurologist_assessment_requested",
]);

function severityColor(trigger) {
  if (URGENT_TRIGGERS.has(trigger)) return "var(--color-danger)";
  if (WARNING_TRIGGERS.has(trigger)) return "var(--color-warning)";
  return "var(--color-primary)";
}

function cleanTitle(subject, fallback) {
  const s = (subject || "").replace(/^\s*JUMP\s*[—–-]\s*/i, "").trim();
  return s || fallback || "Notification";
}

export function NotificationsBell() {
  const { t } = useT();
  const [open, setOpen] = useState(false);
  const [unread, setUnread] = useState(0);
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(false);
  const ref = useRef(null);

  async function loadCount() {
    try {
      const { data } = await api.get("/notifications/unread-count/");
      setUnread(data.unread || 0);
    } catch (_e) {
      // unread count is best-effort
    }
  }

  async function loadList() {
    setLoading(true);
    try {
      const { data } = await api.get("/notifications/");
      setItems(Array.isArray(data) ? data : data.results || []);
    } catch {
      setItems([]);
    } finally {
      setLoading(false);
    }
  }

  async function markRead(id) {
    try {
      await api.post(`/notifications/${id}/read/`, {});
      setItems((it) => it.map((x) => (x.id === id ? { ...x, is_read: true, status: "read" } : x)));
      loadCount();
    } catch (_e) {
      // mark-read is best-effort
    }
  }

  useEffect(() => {
    loadCount();
    const tm = setInterval(loadCount, 30000);
    return () => clearInterval(tm);
  }, []);

  useEffect(() => {
    function onClick(e) {
      if (ref.current && !ref.current.contains(e.target)) setOpen(false);
    }
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, []);

  function toggle() {
    setOpen((o) => {
      const n = !o;
      if (n) loadList();
      return n;
    });
  }

  return (
    <div ref={ref} className="relative">
      <button
        onClick={toggle}
        title={t("notif_title")}
        className="relative inline-flex items-center justify-center rounded-xl border border-border p-2 hover:bg-elevated"
      >
        <BellIcon />
        {unread > 0 && (
          <span className="absolute -top-1 -right-1 inline-flex items-center justify-center rounded-full bg-[var(--color-danger)] text-white text-[0.6rem] font-bold min-w-[1.1rem] h-[1.1rem] px-1">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 mt-2 w-[24rem] max-h-[28rem] overflow-y-auto rounded-2xl border border-border bg-surface shadow-glow z-50">
          <div className="px-4 py-3 border-b border-border flex items-center justify-between">
            <span className="font-semibold">{t("notif_title")}</span>
            <span className="text-xs text-muted">{unread} {t("notif_unread")}</span>
          </div>
          {loading ? (
            <div className="p-5 text-sm text-muted">{t("loading")}</div>
          ) : items.length === 0 ? (
            <div className="p-5 text-sm text-muted">{t("notif_empty")}</div>
          ) : (
            <ul>
              {items.map((n) => {
                const isRead = n.is_read || n.status === "read";
                const accent = severityColor(n.trigger_event);
                const title = cleanTitle(n.subject, n.trigger_event_label);
                const category = n.trigger_event_label;
                return (
                  <li
                    key={n.id}
                    className={`px-4 py-3 border-b border-border last:border-0 ${isRead ? "" : "bg-elevated"}`}
                  >
                    <div className="flex items-start gap-3">
                      <span
                        className="mt-1.5 h-2 w-2 shrink-0 rounded-full"
                        style={{ backgroundColor: isRead ? "var(--color-text-muted)" : accent }}
                      />
                      <div className="min-w-0 flex-1">
                        <p className="text-sm font-medium leading-snug">{title}</p>
                        {category && category !== title && (
                          <span
                            className="mt-1 inline-block rounded-md px-2 py-0.5 text-[0.65rem] font-medium"
                            style={{
                              color: accent,
                              backgroundColor: `color-mix(in oklch, ${accent} 14%, transparent)`,
                            }}
                          >
                            {category}
                          </span>
                        )}
                        <div className="mt-1 flex items-center gap-2">
                          <p className="text-[0.7rem] text-muted">{relTime(n.sent_at || n.created_at)}</p>
                          {n.case_id != null && (
                            <span className="text-[0.7rem] text-muted">· Case #{n.case_id}</span>
                          )}
                        </div>
                      </div>
                      {!isRead && (
                        <button
                          onClick={() => markRead(n.id)}
                          className="shrink-0 text-xs text-[var(--color-primary)] hover:underline"
                        >
                          {t("notif_mark_read")}
                        </button>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

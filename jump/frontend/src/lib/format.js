export function fmtDate(d) {
  if (!d) return "—";
  try {
    const dt = typeof d === "string" ? new Date(d) : d;
    return dt.toLocaleDateString("en-GB", { year: "numeric", month: "short", day: "2-digit" });
  } catch { return String(d); }
}

export function fmtDateTime(d) {
  if (!d) return "—";
  try {
    const dt = typeof d === "string" ? new Date(d) : d;
    return dt.toLocaleString("en-GB", {
      year: "numeric", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit",
    });
  } catch { return String(d); }
}

export function fmtPct(n, digits = 0) {
  if (n == null || isNaN(n)) return "—";
  return `${(n * 100).toFixed(digits)}%`;
}

export function organLabel(o) {
  return ({
    kidney: "Kidney", liver: "Liver",
  })[o] || o;
}

// Issue 6 — redact a national ID for dropdown/option labels: first 6 digits
// replaced with bullets, last 4 visible. e.g. "1234567890" -> "••••••7890".
export function redactNationalId(nid) {
  if (!nid) return "";
  const s = String(nid);
  if (s.length <= 4) return s;
  return "••••••" + s.slice(-4);
}

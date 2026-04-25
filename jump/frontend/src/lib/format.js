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
    heart: "Heart", liver: "Liver", kidney: "Kidney",
    lungs: "Lungs", pancreas: "Pancreas", cornea: "Cornea",
  })[o] || o;
}

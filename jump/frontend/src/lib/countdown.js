import { useEffect, useState } from "react";

export function formatHMS(totalSeconds) {
  const safe = Math.max(0, totalSeconds);
  const h = Math.floor(safe / 3600);
  const m = Math.floor((safe % 3600) / 60);
  const s = safe % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function severityFor(remaining, window) {
  if (window <= 0) return "info";
  const ratio = remaining / window;
  if (ratio < 0.15) return "critical";
  if (ratio < 0.3) return "danger";
  if (ratio < 0.5) return "warning";
  return "success";
}

export function useCountdown(initialSeconds) {
  const [seconds, setSeconds] = useState(initialSeconds || 0);
  useEffect(() => { setSeconds(initialSeconds || 0); }, [initialSeconds]);
  const running = seconds > 0;
  useEffect(() => {
    if (!running) return undefined;
    const id = setInterval(() => setSeconds((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(id);
  }, [running]);
  return seconds;
}

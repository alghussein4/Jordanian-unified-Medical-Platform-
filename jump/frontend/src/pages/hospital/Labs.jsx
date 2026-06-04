import { useEffect, useMemo, useState } from "react";
import { api } from "../../lib/api";
import { Card, BloodPill, PageHeader, Button, Badge } from "../../components/UI";
import { useT } from "../../lib/i18n";

const ORDER = ["O+","O-","A+","A-","B+","B-","AB+","AB-"];
const LOW_THRESHOLD = 20;

export default function Labs() {
  const { t } = useT();
  const [totals, setTotals] = useState(Object.fromEntries(ORDER.map((b) => [b, 0])));
  const [picked, setPicked] = useState([]);
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState(null);

  const load = () => {
    api.get("/surveillance/blood-summary")
      .then((r) => setTotals(r.data?.totals || {}))
      .catch(() => {});
  };

  useEffect(() => { load(); }, []);

  const lowTypes = useMemo(
    () => ORDER.filter((b) => (totals[b] || 0) < LOW_THRESHOLD),
    [totals],
  );

  const toggle = (b) =>
    setPicked((p) => (p.includes(b) ? p.filter((x) => x !== b) : [...p, b]));

  const submit = async () => {
    setSending(true);
    setResult(null);
    try {
      const r = await api.post("/surveillance/request-blood", {
        blood_types: picked,
        note: note.trim(),
      });
      setResult({ ok: true, msg: r.data?.detail || "Request sent to the Ministry of Health." });
      setPicked([]);
      setNote("");
    } catch (e) {
      const msg = e?.response?.data?.detail || "Could not send the request. Please try again.";
      setResult({ ok: false, msg });
    } finally {
      setSending(false);
    }
  };

  return (
    <div>
      <PageHeader title={t("nav_capacity")} subtitle="National blood supply across Jordanian transplant hospitals." />

      <Card>
        <h2 className="display text-lg font-semibold mb-3">National blood supply</h2>
        <div className="grid grid-cols-4 md:grid-cols-8 gap-3">
          {ORDER.map((b) => {
            const low = (totals[b] || 0) < LOW_THRESHOLD;
            return (
              <div
                key={b}
                className={`rounded-xl border p-3 text-center ${low ? "border-[var(--color-danger)]" : "border-border"}`}
              >
                <BloodPill type={b} />
                <p className="display text-2xl font-bold mt-2">{totals[b] || 0}</p>
                <p className="text-[0.65rem] uppercase tracking-widest text-muted">units</p>
              </div>
            );
          })}
        </div>
        {lowTypes.length > 0 && (
          <p className="text-sm text-muted mt-3">
            Low stock ({"<"}{LOW_THRESHOLD} units):{" "}
            {lowTypes.map((b) => (
              <Badge key={b} tone="danger" className="mr-1">{b}</Badge>
            ))}
          </p>
        )}
      </Card>

      <Card className="mt-4">
        <h2 className="display text-lg font-semibold mb-1">Request blood from the Ministry of Health</h2>
        <p className="text-sm text-muted mb-3">
          Select the blood types you need (leave empty to request all), add an optional note,
          and the request will be sent to MOH coordinators.
        </p>

        <div className="flex flex-wrap gap-2 mb-3">
          {ORDER.map((b) => {
            const active = picked.includes(b);
            return (
              <button
                key={b}
                type="button"
                onClick={() => toggle(b)}
                className={`rounded-xl border px-3 py-1.5 text-sm transition ${
                  active
                    ? "border-[var(--color-primary)] text-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_16%,var(--color-surface))]"
                    : "border-border text-text hover:bg-elevated"
                }`}
              >
                {b}
              </button>
            );
          })}
        </div>

        <textarea
          value={note}
          onChange={(e) => setNote(e.target.value)}
          rows={3}
          maxLength={500}
          placeholder="Optional note (e.g. urgency, scheduled surgery, expected demand)…"
          className="w-full rounded-xl border border-border bg-surface px-3 py-2 text-sm mb-3 focus:outline-none focus:border-[var(--color-primary)]"
        />

        <div className="flex items-center gap-3">
          <Button onClick={submit} disabled={sending}>
            {sending ? "Sending…" : "Request from MOH"}
          </Button>
          {result && (
            <Badge tone={result.ok ? "success" : "danger"}>{result.msg}</Badge>
          )}
        </div>
      </Card>
    </div>
  );
}

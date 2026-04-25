import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../../lib/auth";
import { useT } from "../../lib/i18n";
import { Button } from "../../components/UI";
import { Icon } from "../../components/Icons";

const ROLES = [
  { role: "DOCTOR",   email: "doctor@jump.jo", label: "Doctor" },
  { role: "LAB_TECH", email: "lab@jump.jo",    label: "Lab Tech" },
  { role: "MOH",      email: "moh@jump.jo",    label: "Ministry of Health" },
];

export default function Login() {
  const { login } = useAuth();
  const { t } = useT();
  const nav = useNavigate();
  const [role, setRole] = useState("DOCTOR");
  const [email, setEmail] = useState("doctor@jump.jo");
  const [password, setPassword] = useState("JumpDemo!2026");
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(false);

  function pick(r) {
    const item = ROLES.find((x) => x.role === r);
    setRole(r);
    setEmail(item.email);
  }

  async function submit(e) {
    e.preventDefault();
    setErr("");
    setLoading(true);
    try {
      const u = await login(email, password);
      if (u.role === "MOH") nav("/app/coordination");
      else nav("/app/dashboard");
    } catch (ex) {
      setErr(ex?.response?.data?.detail || "Invalid credentials.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={submit} className="w-full max-w-md">
      <h1 className="display text-2xl md:text-3xl font-bold">{t("login_title")}</h1>
      <p className="text-muted text-sm mt-1">{t("login_sub")}</p>

      <div className="mt-6">
        <label>{t("login_role")}</label>
        <div className="grid grid-cols-3 gap-2">
          {ROLES.map((r) => (
            <button
              key={r.role}
              type="button"
              onClick={() => pick(r.role)}
              className={`rounded-xl border px-3 py-3 text-sm transition ${role === r.role ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]" : "border-border hover:bg-elevated"}`}
            >
              {r.label}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-4">
        <label>{t("login_email")}</label>
        <input type="email" value={email} onChange={(e)=>setEmail(e.target.value)} required />
      </div>
      <div className="mt-4">
        <label>{t("login_password")}</label>
        <input type="password" value={password} onChange={(e)=>setPassword(e.target.value)} required />
      </div>

      {err && <p className="mt-3 text-sm text-[var(--color-danger)]">{err}</p>}

      <Button type="submit" size="lg" className="mt-5 w-full" disabled={loading}>
        {loading ? t("loading") : <>{t("login_btn")} <Icon.ArrowRight /></>}
      </Button>

      <div className="mt-6 rounded-xl bg-elevated border border-border p-4 text-xs text-muted">
        <p className="font-semibold text-text mb-1">Demo credentials</p>
        <p>doctor@jump.jo · lab@jump.jo · moh@jump.jo</p>
        <p className="mt-1">Password: <span className="mono text-text">JumpDemo!2026</span></p>
      </div>
    </form>
  );
}

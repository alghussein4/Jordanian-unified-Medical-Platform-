import { useEffect, useState } from "react";
import axios from "axios";
import { Link } from "react-router-dom";
import { useT } from "../../lib/i18n";
import { Button, Card } from "../../components/UI";
import { Icon } from "../../components/Icons";

const STAFF_ROLES = new Set([
  "DOCTOR", "LAB_TECH", "NURSE", "RADIOLOGIST", "NEUROLOGIST",
  "HOSPITAL_COORDINATOR",
]);

const ROLE_OPTIONS = [
  { value: "PATIENT", label: "Patient" },
  { value: "DOCTOR", label: "Doctor" },
  { value: "NURSE", label: "Nurse" },
  { value: "LAB_TECH", label: "Lab Technician" },
  { value: "RADIOLOGIST", label: "Radiologist" },
  { value: "NEUROLOGIST", label: "Neurologist" },
  { value: "HOSPITAL_COORDINATOR", label: "Hospital Transplant Coordinator" },
];

export default function Signup() {
  const { t } = useT();
  const [hospitals, setHospitals] = useState([]);
  const [submitting, setSubmitting] = useState(false);
  const [done, setDone] = useState(null);
  const [error, setError] = useState("");
  const [form, setForm] = useState({
    full_name: "", email: "", role: "PATIENT", hospital_id: "",
    password: "", confirm: "",
  });

  useEffect(() => {
    axios.get("/api/v1/hospitals")
      .then(({ data }) => setHospitals(Array.isArray(data) ? data : data?.results || []))
      .catch(() => setHospitals([]));
  }, []);

  const needsHospital = STAFF_ROLES.has(form.role);

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    if (!form.full_name.trim()) return setError("Please enter your full name.");
    if (!form.email.trim()) return setError("Please enter your email.");
    if (form.password.length < 10) return setError("Password must be at least 10 characters.");
    if (form.password !== form.confirm) return setError("Passwords do not match.");
    if (needsHospital && !form.hospital_id) return setError("Please select your hospital.");

    setSubmitting(true);
    try {
      const payload = {
        full_name: form.full_name.trim(),
        email: form.email.trim().toLowerCase(),
        role: form.role,
        password: form.password,
      };
      if (needsHospital) payload.hospital_id = Number(form.hospital_id);
      const { data } = await axios.post("/api/v1/auth/signup", payload);
      setDone(data);
    } catch (ex) {
      const d = ex?.response?.data;
      const msg =
        d?.detail ||
        (d && typeof d === "object" ? Object.values(d).flat()[0] : null) ||
        "We could not create your account. Please try again.";
      setError(String(msg));
    } finally {
      setSubmitting(false);
    }
  };

  if (done) {
    return (
      <div className="max-w-xl mx-auto px-5 py-14 text-center">
        <div className="inline-flex items-center justify-center w-16 h-16 rounded-full bg-[color-mix(in_oklch,var(--color-primary)_22%,var(--color-surface))] text-[var(--color-primary)] border border-[color-mix(in_oklch,var(--color-primary)_38%,transparent)] mb-5">
          <Icon.Check />
        </div>
        <h1 className="display text-3xl font-bold">Account created</h1>
        <p className="text-muted mt-3">{done.detail}</p>
        {done.username && (
          <p className="text-sm mt-4">
            <span className="text-muted">Your username: </span>
            <span className="mono font-semibold">{done.username}</span>
          </p>
        )}
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Button to="/login">Go to sign in</Button>
          <Button to="/" variant="secondary">Return home</Button>
        </div>
      </div>
    );
  }

  return (
    <div className="max-w-xl mx-auto px-5 py-10 md:py-14">
      <h1 className="display text-3xl font-bold">Create your account</h1>
      <p className="text-muted mt-2">
        Register for access to the JUMP platform. A verification link will be sent to your email address to activate your account.
      </p>

      <Card className="mt-7">
        <form onSubmit={submit} className="grid gap-4">
          <div>
            <label>Full name</label>
            <input
              value={form.full_name}
              onChange={(e) => setForm({ ...form, full_name: e.target.value })}
              placeholder="Yousef Al-Khatib"
              autoComplete="name"
            />
          </div>
          <div>
            <label>Email</label>
            <input
              type="email"
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
              placeholder="you@example.jo"
              autoComplete="email"
            />
          </div>
          <div>
            <label>Account type</label>
            <select
              value={form.role}
              onChange={(e) => setForm({ ...form, role: e.target.value, hospital_id: "" })}
            >
              {ROLE_OPTIONS.map((r) => (
                <option key={r.value} value={r.value}>{r.label}</option>
              ))}
            </select>
          </div>
          {needsHospital && (
            <div>
              <label>Hospital</label>
              <select
                value={form.hospital_id}
                onChange={(e) => setForm({ ...form, hospital_id: e.target.value })}
              >
                <option value="">Select your hospital…</option>
                {hospitals.map((h) => (
                  <option key={h.id} value={h.id}>{h.name_en || h.name}</option>
                ))}
              </select>
            </div>
          )}
          <div className="grid md:grid-cols-2 gap-4">
            <div>
              <label>Password</label>
              <input
                type="password"
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
                placeholder="At least 10 characters"
                autoComplete="new-password"
              />
            </div>
            <div>
              <label>Confirm password</label>
              <input
                type="password"
                value={form.confirm}
                onChange={(e) => setForm({ ...form, confirm: e.target.value })}
                autoComplete="new-password"
              />
            </div>
          </div>

          {error && <p className="text-sm text-[var(--color-danger)]">{error}</p>}

          <div className="flex items-center justify-between pt-1">
            <Link to="/login" className="text-sm text-muted hover:text-text">
              Already have an account? Sign in
            </Link>
            <Button type="submit" disabled={submitting}>
              {submitting ? t("loading", "Loading…") : <>Create account <Icon.ArrowRight /></>}
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}

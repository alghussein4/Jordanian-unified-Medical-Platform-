import { useEffect, useMemo, useState } from "react";
import { api } from "../../lib/api";
import {
  Badge,
  Button,
  Card,
  LoadingBlock,
  PageHeader,
} from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useAuth } from "../../lib/auth";
import { useT } from "../../lib/i18n";
import { fmtDate } from "../../lib/format";

const ROLE_OPTIONS = [
  { value: "DOCTOR", labelKey: "users_role_doctor" },
  { value: "LAB_TECH", labelKey: "users_role_lab" },
  { value: "NURSE", labelKey: "users_role_nurse" },
  { value: "RADIOLOGIST", labelKey: "users_role_radiologist" },
  { value: "NEUROLOGIST", labelKey: "users_role_neurologist" },
  { value: "HOSPITAL_COORDINATOR", labelKey: "users_role_coordinator" },
  { value: "MOH", labelKey: "users_role_moh" },
];

const HOSPITAL_STAFF_ROLES = new Set([
  "DOCTOR", "LAB_TECH", "NURSE", "RADIOLOGIST", "NEUROLOGIST", "HOSPITAL_COORDINATOR",
]);

const _ROLE_TONE = {
  DOCTOR: "info",
  LAB_TECH: "success",
  NURSE: "info",
  RADIOLOGIST: "info",
  HOSPITAL_COORDINATOR: "warning",
  MOH: "warning",
  PATIENT: "muted",
};

function suggestEmail(fullName) {
  // "Dr. Ahmad Al-Nabulsi" → "ahmad.al-nabulsi@jump.jo" → "ahmad.alnabulsi@jump.jo"
  const local = fullName
    .toLowerCase()
    .replace(/^(dr\.?|nurse|eng\.?|prof\.?)\s+/i, "")
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .join(".")
    .replace(/[^a-z0-9.]/g, "");
  return local ? `${local}@jump.jo` : "";
}

const EMPTY_FORM = {
  full_name: "",
  email: "",
  role: "DOCTOR",
  hospital_id: "",
  moh_id: "",
  password: "",
};

export default function Users() {
  const { t } = useT();
  const { user: me } = useAuth();
  const [users, setUsers] = useState([]);
  const [hospitals, setHospitals] = useState([]);
  const [loading, setLoading] = useState(true);
  const [filterRole, setFilterRole] = useState("");
  const [search, setSearch] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const [emailErr, setEmailErr] = useState("");
  const [generated, setGenerated] = useState(null);

  async function refresh() {
    setLoading(true);
    try {
      const [u, h] = await Promise.all([
        api.get("/users/"),
        api.get("/hospitals"),
      ]);
      setUsers(u.data);
      setHospitals(h.data);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return users.filter((u) => {
      if (filterRole && u.role !== filterRole) return false;
      if (!q) return true;
      return (
        u.email.toLowerCase().includes(q) ||
        u.full_name.toLowerCase().includes(q) ||
        (u.hospital?.name_en || "").toLowerCase().includes(q)
      );
    });
  }, [users, filterRole, search]);

  function resetForm() {
    setForm(EMPTY_FORM);
    setErr("");
    setEmailErr("");
    setGenerated(null);
  }

  function openForm() {
    resetForm();
    setShowForm(true);
  }

  function closeForm() {
    setShowForm(false);
    resetForm();
  }

  async function submit(e) {
    e.preventDefault();
    setSaving(true);
    setErr("");
    setEmailErr("");
    setGenerated(null);
    try {
      const payload = {
        email: form.email.trim().toLowerCase(),
        full_name: form.full_name.trim(),
        role: form.role,
        moh_id: form.moh_id.trim(),
      };
      if (form.hospital_id) payload.hospital_id = Number(form.hospital_id);
      if (form.password) payload.password = form.password;

      const r = await api.post("/users/", payload);
      if (r.data.generated_password) {
        setGenerated({
          email: r.data.email,
          password: r.data.generated_password,
        });
      }
      setForm(EMPTY_FORM);
      await refresh();
      if (!r.data.generated_password) {
        setShowForm(false);
      }
    } catch (ex) {
      const data = ex?.response?.data;
      // Detect duplicate-email errors and surface them inline under the email field.
      const emailField = data && typeof data === "object" ? data.email : null;
      if (Array.isArray(emailField) && emailField.length) {
        const msg = String(emailField[0]).toLowerCase();
        setEmailErr(
          msg.includes("exist") || msg.includes("unique") || msg.includes("already")
            ? "This email is already registered in JUMP."
            : String(emailField[0]),
        );
      } else {
        setErr(
          typeof data === "string"
            ? data
            : data?.detail || JSON.stringify(data || { error: ex?.message }),
        );
      }
    } finally {
      setSaving(false);
    }
  }

  async function toggleActive(u) {
    if (u.id === me?.id) return;
    try {
      if (u.is_active) {
        await api.delete(`/users/${u.id}/`);
      } else {
        await api.patch(`/users/${u.id}/`, { is_active: true });
      }
      await refresh();
    } catch (ex) {
      // surface gently — could be wired to a toast
      alert(ex?.response?.data?.detail || "Could not update account.");
    }
  }

  async function _changeRole(u, role) {
    if (u.role === role) return;
    if (u.id === me?.id) return;
    try {
      await api.patch(`/users/${u.id}/`, { role });
      await refresh();
    } catch (ex) {
      alert(ex?.response?.data?.detail || JSON.stringify(ex?.response?.data || {}));
    }
  }

  return (
    <div>
      <PageHeader
        title={t("users_title")}
        subtitle={`${t("users_sub")} ${t("users_role_locked_note")}`}
        right={
          <Button onClick={openForm}>
            <Icon.Plus /> {t("users_new")}
          </Button>
        }
      />

      {generated && (
        <Card className="mb-5 border-[color-mix(in_oklch,var(--color-warning)_45%,transparent)]">
          <div className="flex items-start gap-3">
            <span className="rounded-xl p-2 bg-[color-mix(in_oklch,var(--color-warning)_18%,var(--color-surface))] text-[var(--color-warning)] border border-[color-mix(in_oklch,var(--color-warning)_28%,transparent)]">
              <Icon.Alert />
            </span>
            <div className="flex-1">
              <p className="font-semibold mb-1">{t("users_password_once")}</p>
              <p className="text-sm text-muted mb-3">
                {t("users_password_hint")}
              </p>
              <div className="rounded-xl border border-border bg-elevated p-3 font-mono text-sm flex items-center justify-between gap-3">
                <div>
                  <p className="text-xs text-muted uppercase tracking-wider">
                    {t("login_email")}
                  </p>
                  <p>{generated.email}</p>
                </div>
                <div>
                  <p className="text-xs text-muted uppercase tracking-wider">
                    {t("login_password")}
                  </p>
                  <p>{generated.password}</p>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  type="button"
                  onClick={() => navigator.clipboard?.writeText(generated.password)}
                >
                  {t("users_copy")}
                </Button>
              </div>
              <div className="mt-3 flex justify-end">
                <Button variant="ghost" type="button" onClick={() => setGenerated(null)}>
                  {t("users_dismiss")}
                </Button>
              </div>
            </div>
          </div>
        </Card>
      )}

      {showForm && (
        <Card className="mb-5">
          <form onSubmit={submit} className="grid md:grid-cols-2 gap-4">
            <div>
              <label>{t("users_full_name")}</label>
              <input
                value={form.full_name}
                onChange={(e) => {
                  const name = e.target.value;
                  setForm((f) => ({
                    ...f,
                    full_name: name,
                    // Only auto-fill the email when the user hasn't customised it.
                    email:
                      !f.email || f.email === suggestEmail(f.full_name)
                        ? suggestEmail(name)
                        : f.email,
                  }));
                  setEmailErr("");
                }}
                required
              />
            </div>
            <div>
              <label>{t("login_email")}</label>
              <input
                type="email"
                value={form.email}
                onChange={(e) => { setForm({ ...form, email: e.target.value }); setEmailErr(""); }}
                required
              />
              {emailErr ? (
                <p className="text-xs text-[var(--color-danger)] mt-1">{emailErr}</p>
              ) : (
                <p className="text-xs text-muted mt-1">
                  Suggested from name. Edit if needed. The @jump.jo mailbox must be created
                  separately in GoDaddy.
                </p>
              )}
            </div>
            <div>
              <label>{t("users_role")}</label>
              <select
                value={form.role}
                onChange={(e) => setForm({ ...form, role: e.target.value })}
              >
                {ROLE_OPTIONS.map((r) => (
                  <option key={r.value} value={r.value}>
                    {t(r.labelKey)}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label>{t("users_hospital")}</label>
              <select
                value={form.hospital_id}
                onChange={(e) => setForm({ ...form, hospital_id: e.target.value })}
                disabled={form.role === "MOH"}
                required={HOSPITAL_STAFF_ROLES.has(form.role)}
              >
                <option value="">
                  {form.role === "MOH"
                    ? t("users_hospital_na")
                    : t("users_hospital_pick")}
                </option>
                {hospitals.map((h) => (
                  <option key={h.id} value={h.id}>
                    {h.name_en} — {h.governorate}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label>{t("users_moh_id")}</label>
              <input
                value={form.moh_id}
                onChange={(e) => setForm({ ...form, moh_id: e.target.value })}
                placeholder={t("users_moh_id_hint")}
              />
            </div>
            <div>
              <label>{t("users_password_optional")}</label>
              <input
                type="text"
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
                placeholder={t("users_password_placeholder")}
              />
            </div>
            {err && (
              <p className="md:col-span-2 text-sm text-[var(--color-danger)]">
                {err}
              </p>
            )}
            <div className="md:col-span-2 flex justify-end gap-2">
              <Button variant="ghost" type="button" onClick={closeForm}>
                {t("cancel")}
              </Button>
              <Button type="submit" disabled={saving}>
                {saving ? t("loading") : t("users_create")}
              </Button>
            </div>
          </form>
        </Card>
      )}

      <Card padded={false}>
        <div className="p-4 border-b border-border flex flex-wrap gap-3 items-center">
          <div className="relative flex-1 min-w-[14rem]">
            <Icon.Search className="absolute left-3 top-3.5 text-muted" />
            <input
              className="!pl-10"
              placeholder={t("users_search")}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <select
            value={filterRole}
            onChange={(e) => setFilterRole(e.target.value)}
            className="md:w-56"
          >
            <option value="">{t("users_filter_all_roles")}</option>
            {ROLE_OPTIONS.map((r) => (
              <option key={r.value} value={r.value}>
                {t(r.labelKey)}
              </option>
            ))}
          </select>
        </div>

        {loading ? (
          <div className="p-6">
            <LoadingBlock />
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wider text-muted bg-elevated">
                <tr>
                  <th className="px-4 py-3">{t("users_full_name")}</th>
                  <th className="px-4 py-3">{t("login_email")}</th>
                  <th className="px-4 py-3">{t("users_role")}</th>
                  <th className="px-4 py-3">{t("users_hospital")}</th>
                  <th className="px-4 py-3">{t("users_status")}</th>
                  <th className="px-4 py-3">{t("users_created")}</th>
                  <th className="px-4 py-3 text-right">{t("users_actions")}</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((u) => {
                  const isSelf = u.id === me?.id;
                  return (
                    <tr key={u.id} className="border-t border-border">
                      <td className="px-4 py-3 font-medium">
                        {u.full_name}
                        {isSelf && (
                          <Badge tone="info" className="ml-2">
                            {t("users_you")}
                          </Badge>
                        )}
                      </td>
                      <td className="px-4 py-3 text-muted">{u.email}</td>
                      <td className="px-4 py-3">
                        <select
                          value={u.role}
                          disabled
                          title={t("users_role_locked_note")}
                          className="!py-1.5 !text-sm !rounded-lg w-36 opacity-80 cursor-not-allowed"
                        >
                          {ROLE_OPTIONS.map((r) => (
                            <option key={r.value} value={r.value}>
                              {t(r.labelKey)}
                            </option>
                          ))}
                          {u.role === "PATIENT" && (
                            <option value="PATIENT">{t("users_role_patient")}</option>
                          )}
                        </select>
                      </td>
                      <td className="px-4 py-3 text-muted">
                        {u.hospital?.name_en || "—"}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={u.is_active ? "success" : "muted"}>
                          {u.is_active ? t("users_active") : t("users_inactive")}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-muted">{fmtDate(u.created_at)}</td>
                      <td className="px-4 py-3 text-right">
                        <Button
                          size="sm"
                          variant={u.is_active ? "ghost" : "secondary"}
                          disabled={isSelf}
                          onClick={() => toggleActive(u)}
                        >
                          {u.is_active ? t("users_deactivate") : t("users_reactivate")}
                        </Button>
                      </td>
                    </tr>
                  );
                })}
                {!filtered.length && (
                  <tr>
                    <td colSpan={7} className="px-4 py-10 text-center text-muted">
                      {t("users_empty")}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../../lib/api";
import { Card, BloodPill, Badge, PageHeader, Button, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtDate } from "../../lib/format";

export default function Patients() {
  const { t } = useT();
  const navigate = useNavigate();
  const [patients, setPatients] = useState([]);
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get("/patients/").then((r) => setPatients(Array.isArray(r.data) ? r.data : r.data.results || [])).finally(()=>setLoading(false));
  }, []);

  const filtered = useMemo(() => {
    const t = q.toLowerCase();
    return patients.filter((p) =>
      !t || p.full_name_en.toLowerCase().includes(t) || p.national_id.includes(t) || p.full_name_ar.includes(t)
    );
  }, [patients, q]);

  return (
    <div>
      <PageHeader
        title={t("nav_patients")}
        subtitle={`${patients.length} patients on file`}
        right={<Button to="/app/patients/new"><Icon.Plus /> {t("patients_new")}</Button>}
      />

      <Card padded={false}>
        <div className="p-4 border-b border-border">
          <div className="relative">
            <Icon.Search className="absolute left-3 top-3.5 text-muted" />
            <input
              className="!pl-10"
              placeholder={t("patients_search")}
              value={q}
              onChange={(e)=>setQ(e.target.value)}
            />
          </div>
        </div>
        {loading ? (
          <div className="p-6"><LoadingBlock /></div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wider text-muted bg-elevated">
                <tr>
                  <th className="px-4 py-3">Name</th>
                  <th className="px-4 py-3">National ID</th>
                  <th className="px-4 py-3">Blood</th>
                  <th className="px-4 py-3">Sex</th>
                  <th className="px-4 py-3">DOB</th>
                  <th className="px-4 py-3">Governorate</th>
                  <th className="px-4 py-3 text-right">History</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((p) => (
                  <tr
                    key={p.id}
                    role="link"
                    tabIndex={0}
                    onClick={() => navigate(`/app/patients/${p.id}`)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        navigate(`/app/patients/${p.id}`);
                      }
                    }}
                    className="border-t border-border hover:bg-elevated/40 cursor-pointer focus:outline-none focus:ring-2 focus:ring-[var(--color-primary)]"
                  >
                    <td className="px-4 py-3">
                      <Link to={`/app/patients/${p.id}`} className="block" onClick={(e)=>e.stopPropagation()}>
                        <p className="font-medium hover:underline">{p.full_name_en}</p>
                        <p className="text-xs text-muted ar">{p.full_name_ar}</p>
                      </Link>
                    </td>
                    <td className="px-4 py-3 mono text-xs">{p.national_id}</td>
                    <td className="px-4 py-3"><BloodPill type={p.blood_type} /></td>
                    <td className="px-4 py-3">{p.sex}</td>
                    <td className="px-4 py-3">{fmtDate(p.dob)}</td>
                    <td className="px-4 py-3">{p.governorate}</td>
                    <td className="px-4 py-3 text-right">
                      <Badge tone="muted">{p.history_count}</Badge>
                    </td>
                  </tr>
                ))}
                {filtered.length === 0 && (
                  <tr><td colSpan={7} className="px-4 py-8 text-center text-muted">No matches.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

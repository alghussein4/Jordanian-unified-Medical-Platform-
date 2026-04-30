import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { api } from "../../lib/api";
import { Card, BloodPill, Badge, PageHeader, Button, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtDate } from "../../lib/format";

export default function PatientDetail() {
  const { id } = useParams();
  const { t } = useT();
  const [patient, setPatient] = useState(null);
  const [docs, setDocs] = useState([]);
  const [viability, setViability] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    Promise.all([
      api.get(`/patients/${id}/`),
      api.get("/records/documents/"),
      api.get(`/records/viability/${id}`),
    ])
      .then(([p, d, v]) => {
        if (!alive) return;
        setPatient(p.data);
        const list = Array.isArray(d.data) ? d.data : d.data.results || [];
        setDocs(list.filter((x) => x.patient === Number(id) || x.patient_id === Number(id)));
        setViability(Array.isArray(v.data) ? v.data : []);
      })
      .catch((e) => alive && setError(e?.response?.status === 404 ? "not_found" : "error"))
      .finally(() => alive && setLoading(false));
    return () => { alive = false; };
  }, [id]);

  if (loading) return <div className="p-6"><LoadingBlock /></div>;
  if (error) {
    return (
      <Card padded>
        <p className="text-muted">
          {error === "not_found" ? "Patient not found." : "Could not load patient details. Please try again."}
        </p>
        <Button to="/app/patients" className="mt-3">{t("back")}</Button>
      </Card>
    );
  }
  if (!patient) return null;

  const verdictTone = (v) => {
    switch (v) {
      case "suitable":     return "success";
      case "caution":      return "warning";
      case "not_suitable": return "danger";
      case "viable":       return "success";
      case "marginal":     return "warning";
      default:             return "muted";
    }
  };
  const verdictLabel = (v) => (v ? v.replace(/_/g, " ") : "—");

  return (
    <div>
      <PageHeader
        title={patient.full_name_en}
        subtitle={<span className="ar text-muted">{patient.full_name_ar}</span>}
        right={
          <div className="flex gap-2">
            <Button variant="ghost" to="/app/patients">{t("back")}</Button>
            <Button to="/app/imaging"><Icon.Doc /> {t("nav_imaging")}</Button>
          </div>
        }
      />

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-6">
        <Card padded>
          <p className="text-xs uppercase tracking-wider text-muted mb-2">National ID</p>
          <p className="mono text-sm">{patient.national_id}</p>
        </Card>
        <Card padded>
          <p className="text-xs uppercase tracking-wider text-muted mb-2">Blood / Sex / DOB</p>
          <div className="flex items-center gap-3">
            <BloodPill type={patient.blood_type} />
            <span className="text-sm">{patient.sex}</span>
            <span className="text-sm text-muted">{fmtDate(patient.dob)}</span>
          </div>
        </Card>
        <Card padded>
          <p className="text-xs uppercase tracking-wider text-muted mb-2">Governorate / History</p>
          <div className="flex items-center gap-3">
            <span className="text-sm">{patient.governorate}</span>
            <Badge tone="muted">{patient.history_count} records</Badge>
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <Card padded>
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-semibold">{t("intel_viability")}</h3>
            <Badge tone="muted">{viability.length}</Badge>
          </div>
          {viability.length === 0 ? (
            <p className="text-sm text-muted">No assessments on file.</p>
          ) : (
            <ul className="space-y-2">
              {viability.map((v) => (
                <li key={v.id} className="flex items-center justify-between border-b border-border last:border-0 pb-2">
                  <div>
                    <p className="text-sm font-medium capitalize">{v.organ}</p>
                    {v.rationale && <p className="text-xs text-muted">{v.rationale}</p>}
                  </div>
                  <Badge tone={verdictTone(v.verdict)}>{verdictLabel(v.verdict)}</Badge>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card padded>
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-semibold">{t("nav_records")}</h3>
            <Badge tone="muted">{docs.length}</Badge>
          </div>
          {docs.length === 0 ? (
            <p className="text-sm text-muted">No documents uploaded yet.</p>
          ) : (
            <ul className="space-y-2">
              {docs.map((d) => (
                <li key={d.id} className="flex items-center justify-between border-b border-border last:border-0 pb-2">
                  <div className="min-w-0">
                    <p className="text-sm font-medium truncate">{d.original_filename || d.filename || `Document #${d.id}`}</p>
                    <p className="text-xs text-muted">{d.kind || d.document_type || "—"} · {fmtDate(d.uploaded_at || d.created_at)}</p>
                  </div>
                  <Badge tone="muted">{d.status || "—"}</Badge>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}

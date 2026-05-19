import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { useT } from "../../lib/i18n";
import { Card, PageHeader, Empty, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";

export default function PatientHospitals() {
  const { t, lang } = useT();
  const [hospitals, setHospitals] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get("/patients/my/hospitals/")
      .then((r) => setHospitals(Array.isArray(r.data) ? r.data : []))
      .catch((err) => {
        setError(err?.response?.data?.detail || t("patient_no_record"));
      })
      .finally(() => setLoading(false));
    // One-shot fetch on mount; `t` is only used inside the catch handler.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (loading) return <div className="p-6"><LoadingBlock label={t("loading")} /></div>;

  return (
    <div>
      <PageHeader
        title={t("patient_hospitals_title")}
        subtitle={t("patient_hospitals_sub")}
      />

      {error && (
        <Card className="mb-4">
          <p className="text-[var(--color-danger)] text-sm">{error}</p>
        </Card>
      )}

      {!error && hospitals.length === 0 && (
        <Empty title={t("patient_empty_hospitals")} />
      )}

      <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {hospitals.map((h) => {
          const name = lang === "ar" && h.name_ar ? h.name_ar : h.name_en;
          return (
            <Card key={h.id}>
              <div className="flex items-start gap-3">
                <span className="inline-flex rounded-xl p-2.5 bg-[color-mix(in_oklch,var(--color-primary)_14%,var(--color-surface))] text-[var(--color-primary)] shrink-0">
                  <Icon.Globe />
                </span>
                <div className="min-w-0">
                  <p className="font-semibold text-sm leading-snug">{name}</p>
                  <p className="text-xs text-muted mt-1">{h.governorate}</p>
                </div>
              </div>
            </Card>
          );
        })}
      </div>
    </div>
  );
}

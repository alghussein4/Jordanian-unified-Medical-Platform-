import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { useT } from "../../lib/i18n";
import { Card, PageHeader, BloodPill, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";

function InfoRow({ label, value }) {
  return (
    <li className="flex items-start justify-between gap-4 py-3 border-b border-border last:border-0">
      <span className="text-sm text-muted shrink-0">{label}</span>
      <span className="text-sm font-medium text-right">{value ?? "—"}</span>
    </li>
  );
}

export default function PatientProfile() {
  const { t, lang } = useT();
  const [profile, setProfile] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get("/patients/my/profile/")
      .then((r) => setProfile(r.data))
      .catch((err) => {
        setError(err?.response?.data?.detail || t("patient_no_record"));
      })
      .finally(() => setLoading(false));
    // One-shot fetch on mount; `t` is only used inside the catch handler.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (loading) return <div className="p-6"><LoadingBlock label={t("loading")} /></div>;

  if (error || !profile) {
    return (
      <div className="p-6">
        <Card>
          <p className="text-[var(--color-danger)] text-sm">{error || t("patient_no_record")}</p>
        </Card>
      </div>
    );
  }

  const name = lang === "ar" && profile.full_name_ar ? profile.full_name_ar : profile.full_name_en;
  const list = (arr) => (Array.isArray(arr) && arr.length ? arr.join(", ") : null);

  return (
    <div>
      <PageHeader
        title={t("patient_profile_title")}
        subtitle={t("patient_profile_sub")}
      />

      <div className="grid md:grid-cols-2 gap-4">

        {/* Personal info */}
        <Card>
          <div className="flex items-center gap-3 mb-4 pb-4 border-b border-border">
            <span className="inline-flex rounded-2xl p-3 bg-[color-mix(in_oklch,var(--color-primary)_14%,var(--color-surface))] text-[var(--color-primary)]">
              <Icon.Donor />
            </span>
            <div>
              <p className="font-semibold text-lg display leading-tight">{name}</p>
              <p className="text-xs text-muted mono">{profile.national_id}</p>
            </div>
          </div>

          <ul>
            <InfoRow label={t("patient_field_national_id")} value={<span className="mono">{profile.national_id}</span>} />
            <InfoRow
              label={t("patient_field_dob")}
              value={profile.dob ? new Date(profile.dob).toLocaleDateString() : "—"}
            />
            <InfoRow
              label={t("patient_field_blood")}
              value={profile.blood_type ? <BloodPill type={profile.blood_type} /> : "—"}
            />
            <InfoRow
              label={t("patient_field_sex")}
              value={
                profile.sex === "M"
                  ? (lang === "ar" ? "ذكر" : "Male")
                  : (lang === "ar" ? "أنثى" : "Female")
              }
            />
            <InfoRow label={t("patient_field_gov")} value={profile.governorate} />
            <InfoRow
              label={t("patient_field_since")}
              value={profile.created_at ? new Date(profile.created_at).toLocaleDateString() : "—"}
            />
          </ul>
        </Card>

        {/* Hospital info */}
        <Card>
          <div className="flex items-center gap-3 mb-4 pb-4 border-b border-border">
            <span className="inline-flex rounded-2xl p-3 bg-[color-mix(in_oklch,var(--color-success)_14%,var(--color-surface))] text-[var(--color-success)]">
              <Icon.Globe />
            </span>
            <p className="font-semibold display">{t("patient_field_hospital")}</p>
          </div>

          {profile.hospital ? (
            <ul>
              <InfoRow
                label={t("patient_hospital_name")}
                value={lang === "ar" && profile.hospital.name_ar ? profile.hospital.name_ar : profile.hospital.name_en}
              />
              <InfoRow label={t("patient_hospital_gov")} value={profile.hospital.governorate} />
            </ul>
          ) : (
            <p className="text-sm text-muted">—</p>
          )}

          <div className="mt-6 rounded-xl border border-border bg-[color-mix(in_oklch,var(--color-warning)_10%,var(--color-surface))] p-4">
            <div className="flex items-start gap-2">
              <Icon.Info className="text-[var(--color-warning)] shrink-0 mt-0.5" />
              <p className="text-xs text-muted leading-relaxed">
                {t("patient_profile_sub")}
              </p>
            </div>
          </div>
        </Card>

      </div>

      {/* Clinical summary — patient-safe subset (staff-only fields excluded) */}
      <div className="mt-4">
        <Card>
          <div className="flex items-center gap-3 mb-4 pb-4 border-b border-border">
            <span className="inline-flex rounded-2xl p-3 bg-[color-mix(in_oklch,var(--color-primary)_14%,var(--color-surface))] text-[var(--color-primary)]">
              <Icon.Doc />
            </span>
            <div>
              <p className="font-semibold display">{t("patient_clinical_title")}</p>
              <p className="text-xs text-muted">{t("patient_clinical_sub")}</p>
            </div>
          </div>

          <div className="grid md:grid-cols-2 gap-x-8">
            <ul>
              <InfoRow label={t("patient_field_diagnosis")} value={profile.primary_diagnosis || null} />
              <InfoRow label={t("patient_field_secondary")} value={list(profile.secondary_diagnoses)} />
              <InfoRow label={t("patient_field_unos")} value={profile.unos_status || null} />
              <InfoRow
                label={t("patient_field_waiting_since")}
                value={profile.waiting_list_since ? new Date(profile.waiting_list_since).toLocaleDateString() : null}
              />
            </ul>
            <ul>
              <InfoRow
                label={t("patient_field_gfr")}
                value={profile.gfr != null ? `${profile.gfr} mL/min/1.73m²` : null}
              />
              <InfoRow label={t("patient_field_meld")} value={profile.meld_score != null ? profile.meld_score : null} />
              <InfoRow label={t("patient_field_medications")} value={list(profile.current_medications)} />
              <InfoRow label={t("patient_field_allergies")} value={list(profile.allergies)} />
              <InfoRow label={t("patient_field_referring")} value={profile.referring_physician || null} />
            </ul>
          </div>

          <div className="mt-4 rounded-xl border border-border bg-[color-mix(in_oklch,var(--color-warning)_10%,var(--color-surface))] p-4">
            <div className="flex items-start gap-2">
              <Icon.Info className="text-[var(--color-warning)] shrink-0 mt-0.5" />
              <p className="text-xs text-muted leading-relaxed">{t("patient_clinical_note")}</p>
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}

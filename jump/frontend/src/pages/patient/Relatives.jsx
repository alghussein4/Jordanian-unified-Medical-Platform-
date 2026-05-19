import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { useT } from "../../lib/i18n";
import { Card, PageHeader, Badge, Empty, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";

const REL_TONE = {
  spouse:  "info",
  parent:  "success",
  child:   "warning",
  sibling: "muted",
  other:   "muted",
};

const REL_LABEL_EN = {
  spouse: "Spouse", parent: "Parent", child: "Child", sibling: "Sibling", other: "Other",
};
const REL_LABEL_AR = {
  spouse: "زوج/زوجة", parent: "والد/والدة", child: "ابن/ابنة", sibling: "أخ/أخت", other: "أخرى",
};

export default function PatientRelatives() {
  const { t, lang } = useT();
  const [relatives, setRelatives] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get("/patients/my/relatives/")
      .then((r) => setRelatives(Array.isArray(r.data) ? r.data : []))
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
        title={t("patient_relatives_title")}
        subtitle={t("patient_relatives_sub")}
      />

      {error && (
        <Card className="mb-4">
          <p className="text-[var(--color-danger)] text-sm">{error}</p>
        </Card>
      )}

      {!error && relatives.length === 0 && (
        <Empty title={t("patient_empty_relatives")} />
      )}

      <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {relatives.map((rel) => {
          const relLabel = lang === "ar"
            ? (REL_LABEL_AR[rel.relationship] || rel.relationship)
            : (REL_LABEL_EN[rel.relationship] || rel.relationship);

          return (
            <Card key={rel.id}>
              <div className="flex items-start gap-3 mb-3">
                <span className="inline-flex rounded-xl p-2.5 bg-[color-mix(in_oklch,var(--color-primary)_14%,var(--color-surface))] text-[var(--color-primary)] shrink-0">
                  <Icon.Users />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="font-semibold text-sm leading-snug">{rel.full_name}</p>
                  <Badge tone={REL_TONE[rel.relationship] || "muted"} className="mt-1">
                    {relLabel}
                  </Badge>
                </div>
              </div>

              <ul className="space-y-2 mt-3 pt-3 border-t border-border">
                {rel.phone && (
                  <li className="flex items-center gap-2 text-xs text-muted">
                    <Icon.Check className="shrink-0" />
                    <span className="mono">{rel.phone}</span>
                  </li>
                )}
                {rel.national_id && (
                  <li className="flex items-center gap-2 text-xs text-muted">
                    <Icon.Doc className="shrink-0" />
                    <span className="mono">{rel.national_id}</span>
                  </li>
                )}
                {rel.notes && (
                  <li className="text-xs text-muted leading-relaxed">{rel.notes}</li>
                )}
              </ul>
            </Card>
          );
        })}
      </div>
    </div>
  );
}

import { useEffect, useMemo, useState } from "react";
import { Card, Badge, LoadingBlock } from "../../components/UI";
import { api } from "../../lib/api";
import { useT } from "../../lib/i18n";

const TABS = [
  { key: "religious", label: "portal_faq_religious" },
  { key: "medical",   label: "portal_faq_medical" },
  { key: "legal",     label: "portal_faq_legal" },
  { key: "process",   label: "portal_faq_process" },
];

export default function Faq() {
  const { t, lang } = useT();
  const [items, setItems] = useState([]);
  const [tab, setTab] = useState("religious");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get("/portal/faq")
      .then((r) => setItems(r.data))
      .finally(() => setLoading(false));
  }, []);

  const filtered = useMemo(() => items.filter((q) => q.category === tab), [items, tab]);

  return (
    <div className="max-w-4xl mx-auto px-5 py-10 md:py-14">
      <h1 className="display text-3xl md:text-4xl font-bold">{t("portal_faq_title")}</h1>
      <p className="text-muted mt-2">Honest, plain-language answers — verified by the Ministry of Health.</p>

      <div className="mt-6 flex flex-wrap gap-2">
        {TABS.map((tb) => (
          <button
            key={tb.key}
            onClick={() => setTab(tb.key)}
            className={`rounded-full border px-4 py-2 text-sm transition ${tab === tb.key ? "border-[var(--color-primary)] bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]" : "border-border hover:bg-elevated"}`}
          >
            {t(tb.label)}
          </button>
        ))}
      </div>

      <div className="mt-6 space-y-3">
        {loading && <LoadingBlock />}
        {filtered.map((q) => (
          <Card key={q.id}>
            <p className="display font-semibold text-lg">{lang === "ar" && q.question_ar ? q.question_ar : q.question_en}</p>
            <p className="text-muted text-sm mt-2">{lang === "ar" && q.answer_ar ? q.answer_ar : q.answer_en}</p>
            <div className="mt-3"><Badge tone="info">{q.category}</Badge></div>
          </Card>
        ))}
        {!loading && filtered.length === 0 && (
          <p className="text-muted text-sm">No questions in this category yet.</p>
        )}
      </div>
    </div>
  );
}

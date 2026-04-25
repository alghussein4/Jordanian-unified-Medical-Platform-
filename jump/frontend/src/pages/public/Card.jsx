import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import axios from "axios";
import { QRCodeSVG } from "qrcode.react";
import { Card, Button, Badge, LoadingBlock } from "../../components/UI";
import { Icon } from "../../components/Icons";
import { useT } from "../../lib/i18n";
import { fmtDate } from "../../lib/format";

export default function CardPage() {
  const { token } = useParams();
  const { t } = useT();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState(null);

  useEffect(() => {
    if (token === "demo") {
      setData({
        full_name: "Yousef Al-Khatib",
        national_id: "9871234567",
        dob: "1981-03-14",
        organs_pledged: ["heart","liver","kidney","lungs","pancreas","cornea"],
        signed_at: new Date().toISOString(),
        qr_token: "DEMO-TOKEN-FOR-DISPLAY",
        family_notified: true,
      });
      setLoading(false);
      return;
    }
    axios.get(`/api/v1/portal/card/${token}`)
      .then((r) => setData(r.data))
      .catch((e) => setErr(e?.response?.status === 404 ? "Card not found" : "Could not load card"))
      .finally(() => setLoading(false));
  }, [token]);

  if (loading) return <div className="max-w-3xl mx-auto p-8"><LoadingBlock /></div>;
  if (err) return (
    <div className="max-w-3xl mx-auto p-8 text-center">
      <h2 className="display text-xl font-semibold">{err}</h2>
      <Link to="/" className="text-[var(--color-primary)] underline">Return home</Link>
    </div>
  );

  return (
    <div className="max-w-3xl mx-auto px-5 py-10 md:py-14">
      <header className="text-center">
        <h1 className="display text-3xl md:text-4xl font-bold">{t("portal_finish_title")}</h1>
        <p className="text-muted mt-2">{t("portal_finish_sub")}</p>
      </header>

      <Card className="mt-8 overflow-hidden" padded={false}>
        <div className="bg-[color-mix(in_oklch,var(--color-primary)_28%,var(--color-bg))] text-[var(--color-primary-fg)] p-6 grid md:grid-cols-3 gap-4 items-center">
          <div className="md:col-span-2">
            <p className="text-xs uppercase tracking-widest opacity-70">JUMP donor card</p>
            <p className="display text-2xl md:text-3xl font-bold mt-1">{data.full_name}</p>
            <p className="text-sm opacity-80 mt-1">National ID • {data.national_id}</p>
            <div className="flex flex-wrap gap-2 mt-3">
              {data.organs_pledged.map((o) => (
                <span key={o} className="rounded-full bg-black/30 px-3 py-1 text-xs uppercase tracking-widest">{o}</span>
              ))}
            </div>
          </div>
          <div className="bg-white p-3 rounded-xl mx-auto">
            <QRCodeSVG value={`https://jump.health.gov.jo/card/${data.qr_token}`} size={120} />
          </div>
        </div>
        <div className="grid md:grid-cols-3 p-5 text-sm">
          <Stat label="Pledged on" value={fmtDate(data.signed_at)} />
          <Stat label="Date of birth" value={fmtDate(data.dob)} />
          <Stat label="Family notified" value={data.family_notified ? "Yes" : "Not yet"} />
        </div>
      </Card>

      <p className="mt-3 text-center text-xs text-muted">{t("portal_card_qr_label")}</p>

      <div className="mt-6 grid md:grid-cols-2 gap-3">
        <Button to="/faq" variant="secondary">{t("portal_faq_title")}</Button>
        <Button onClick={() => window.print()}>
          <Icon.Doc /> Save / Print
        </Button>
      </div>
    </div>
  );
}

function Stat({ label, value }) {
  return (
    <div className="px-2 py-1">
      <p className="text-[0.6rem] uppercase tracking-widest text-muted">{label}</p>
      <p className="font-semibold">{value}</p>
    </div>
  );
}

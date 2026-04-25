import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../lib/api";
import { Card, Button, PageHeader } from "../../components/UI";
import { useT } from "../../lib/i18n";

const BLOOD = ["O+","O-","A+","A-","B+","B-","AB+","AB-"];
const GOVS = ["Amman","Irbid","Zarqa","Aqaba","Mafraq","Balqa","Karak","Madaba","Jerash","Ajloun","Tafilah","Ma'an"];

export default function NewPatient() {
  const { t } = useT();
  const nav = useNavigate();
  const [form, setForm] = useState({
    national_id: "", full_name_en: "", full_name_ar: "",
    dob: "", blood_type: "O+", sex: "M", governorate: "Amman",
  });
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setSaving(true); setErr("");
    try {
      await api.post("/patients/", form);
      nav("/app/patients");
    } catch (ex) {
      setErr(ex?.response?.data?.detail || JSON.stringify(ex?.response?.data || {}));
    } finally { setSaving(false); }
  }

  return (
    <div>
      <PageHeader title={t("patients_new")} subtitle="Add a new patient to your hospital's roster." />
      <Card>
        <form onSubmit={submit} className="grid md:grid-cols-2 gap-4">
          <div>
            <label>National ID</label>
            <input value={form.national_id} onChange={(e)=>setForm({...form, national_id: e.target.value})} required />
          </div>
          <div>
            <label>Date of birth</label>
            <input type="date" value={form.dob} onChange={(e)=>setForm({...form, dob: e.target.value})} required />
          </div>
          <div>
            <label>Full name (English)</label>
            <input value={form.full_name_en} onChange={(e)=>setForm({...form, full_name_en: e.target.value})} required />
          </div>
          <div>
            <label>الاسم الكامل (Arabic)</label>
            <input dir="rtl" className="ar" value={form.full_name_ar} onChange={(e)=>setForm({...form, full_name_ar: e.target.value})} />
          </div>
          <div>
            <label>Blood type</label>
            <select value={form.blood_type} onChange={(e)=>setForm({...form, blood_type: e.target.value})}>
              {BLOOD.map((b)=> <option key={b}>{b}</option>)}
            </select>
          </div>
          <div>
            <label>Sex</label>
            <select value={form.sex} onChange={(e)=>setForm({...form, sex: e.target.value})}>
              <option value="M">Male</option><option value="F">Female</option>
            </select>
          </div>
          <div className="md:col-span-2">
            <label>Governorate</label>
            <select value={form.governorate} onChange={(e)=>setForm({...form, governorate: e.target.value})}>
              {GOVS.map((g)=> <option key={g}>{g}</option>)}
            </select>
          </div>
          {err && <p className="md:col-span-2 text-sm text-[var(--color-danger)]">{err}</p>}
          <div className="md:col-span-2 flex justify-end gap-2">
            <Button variant="ghost" type="button" onClick={()=>nav(-1)}>{t("cancel")}</Button>
            <Button type="submit" disabled={saving}>{saving ? t("loading") : t("save")}</Button>
          </div>
        </form>
      </Card>
    </div>
  );
}

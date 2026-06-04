"""
Management command: seed_demo
Creates demo hospitals, doctors, lab techs, and 10 patients with full data.
Safe to re-run — uses get_or_create throughout.
"""

import random
from datetime import date, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.accounts.models import Hospital, User
from apps.patients.models import Patient, MedicalHistoryEntry, Relative
from apps.surveillance.models import HospitalReadinessSnapshot

DEMO_PASSWORD = "JumpDemo!2026"

BLOOD_TYPES = ["O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-"]


HOSPITALS = [
    {"name_en": "Jordan University Hospital",      "name_ar": "مستشفى الجامعة الأردنية",       "governorate": "Amman",  "is_transplant_authorized": True,  "lat": 31.9926, "lng": 35.8641},
    {"name_en": "King Hussein Medical Center",     "name_ar": "المركز الطبي الملكي",            "governorate": "Amman",  "is_transplant_authorized": True,  "lat": 31.9700, "lng": 35.9300},
    {"name_en": "Al-Bashir Hospital",              "name_ar": "مستشفى البشير",                  "governorate": "Amman",  "is_transplant_authorized": False, "lat": 31.9450, "lng": 35.9200},
    {"name_en": "King Abdullah University Hospital","name_ar": "مستشفى الملك عبدالله الجامعي",  "governorate": "Irbid",  "is_transplant_authorized": True,  "lat": 32.5568, "lng": 35.8469},
    {"name_en": "Princess Basma Hospital",         "name_ar": "مستشفى الأميرة بسمة",            "governorate": "Irbid",  "is_transplant_authorized": False, "lat": 32.5500, "lng": 35.8500},
    {"name_en": "Zarqa Government Hospital",       "name_ar": "مستشفى الزرقاء الحكومي",         "governorate": "Zarqa",  "is_transplant_authorized": False, "lat": 32.0709, "lng": 36.0882},
    {"name_en": "Prince Hamzah Hospital",          "name_ar": "مستشفى الأمير حمزة",             "governorate": "Amman",  "is_transplant_authorized": True,  "lat": 31.9800, "lng": 35.8900},
    {"name_en": "Al-Karak Government Hospital",    "name_ar": "مستشفى الكرك الحكومي",           "governorate": "Karak",  "is_transplant_authorized": False, "lat": 31.1794, "lng": 35.7044},
]


DOCTORS = [
    {"email": "dr.omar@jump.jo",    "full_name": "Dr. Omar Al-Khalidi",    "hospital_idx": 0},
    {"email": "dr.layla@jump.jo",   "full_name": "Dr. Layla Mansour",      "hospital_idx": 0},
    {"email": "dr.tariq@jump.jo",   "full_name": "Dr. Tariq Nasser",       "hospital_idx": 1},
    {"email": "dr.hana@jump.jo",    "full_name": "Dr. Hana Al-Zoubi",      "hospital_idx": 1},
    {"email": "dr.yusuf@jump.jo",   "full_name": "Dr. Yusuf Barakat",      "hospital_idx": 2},
    {"email": "dr.rima@jump.jo",    "full_name": "Dr. Rima Haddad",        "hospital_idx": 3},
    {"email": "dr.khaled@jump.jo",  "full_name": "Dr. Khaled Al-Rashid",   "hospital_idx": 3},
    {"email": "dr.sana@jump.jo",    "full_name": "Dr. Sana Issa",          "hospital_idx": 4},
    {"email": "dr.ibrahim@jump.jo", "full_name": "Dr. Ibrahim Qasim",      "hospital_idx": 5},
    {"email": "dr.nadia@jump.jo",   "full_name": "Dr. Nadia Al-Farsi",     "hospital_idx": 6},
]


LAB_TECHS = [
    {"email": "lab.ali@jump.jo",     "full_name": "Ali Hamdan",      "hospital_idx": 0},
    {"email": "lab.maya@jump.jo",    "full_name": "Maya Saleh",      "hospital_idx": 0},
    {"email": "lab.faris@jump.jo",   "full_name": "Faris Al-Omoush", "hospital_idx": 1},
    {"email": "lab.dina@jump.jo",    "full_name": "Dina Tawfiq",     "hospital_idx": 1},
    {"email": "lab.waleed@jump.jo",  "full_name": "Waleed Nassar",   "hospital_idx": 2},
    {"email": "lab.ruba@jump.jo",    "full_name": "Ruba Kamal",      "hospital_idx": 3},
    {"email": "lab.samir@jump.jo",   "full_name": "Samir Yousef",    "hospital_idx": 4},
    {"email": "lab.hala@jump.jo",    "full_name": "Hala Bisharat",   "hospital_idx": 5},
    {"email": "lab.ziad@jump.jo",    "full_name": "Ziad Al-Masri",   "hospital_idx": 6},
    {"email": "lab.rana@jump.jo",    "full_name": "Rana Marzouq",    "hospital_idx": 7},
]


PATIENTS_DATA = [
    {
        "national_id": "9801234567",
        "full_name_en": "Ahmed Al-Rashid",
        "full_name_ar": "أحمد الراشد",
        "dob": date(1988, 3, 14),
        "blood_type": "O+",
        "sex": "M",
        "governorate": "Amman",
        "hospital_idx": 0,
        "history": [
            {"kind": "diagnosis",  "title": "Type 2 Diabetes Mellitus",       "body": "HbA1c 8.2%. Started on Metformin 500mg twice daily.", "days_ago": 180},
            {"kind": "medication", "title": "Metformin 500mg",                 "body": "Twice daily with meals. Monitor renal function every 6 months.", "days_ago": 180},
            {"kind": "lab_result", "title": "Complete Blood Count",            "body": "WBC 7.2, RBC 5.1, Hgb 14.3, Hct 42%, Platelets 230K. All within normal limits.", "days_ago": 90},
            {"kind": "lab_result", "title": "HbA1c Follow-up",                 "body": "HbA1c improved to 7.1%. Fasting glucose 126 mg/dL.", "days_ago": 60},
            {"kind": "radiology",  "title": "Chest X-Ray",                     "body": "No acute cardiopulmonary process. Lungs clear bilaterally.", "days_ago": 90},
        ],
        "relatives": [
            {"full_name": "Fatima Al-Rashid",  "relationship": "spouse",  "phone": "+962795001001", "national_id": "9901234568"},
            {"full_name": "Hassan Al-Rashid",  "relationship": "parent",  "phone": "+962795001002", "national_id": "6001234567"},
        ],
    },
    {
        "national_id": "9502345678",
        "full_name_en": "Layla Al-Zoubi",
        "full_name_ar": "ليلى الزعبي",
        "dob": date(1995, 7, 22),
        "blood_type": "A+",
        "sex": "F",
        "governorate": "Irbid",
        "hospital_idx": 3,
        "history": [
            {"kind": "diagnosis",  "title": "Iron Deficiency Anemia",          "body": "Ferritin 8 ng/mL, serum iron 45 mcg/dL. Initiated oral iron supplementation.", "days_ago": 120},
            {"kind": "medication", "title": "Ferrous Sulfate 325mg",            "body": "Once daily on empty stomach. Vitamin C co-administration advised.", "days_ago": 120},
            {"kind": "lab_result", "title": "Iron Studies Panel",              "body": "Serum iron 45 mcg/dL, TIBC 420 mcg/dL, ferritin 8 ng/mL, transferrin saturation 11%.", "days_ago": 120},
            {"kind": "lab_result", "title": "Iron Studies Follow-up",          "body": "Ferritin improved to 22 ng/mL. Continue supplementation for 3 more months.", "days_ago": 45},
            {"kind": "surgery",    "title": "Appendectomy",                    "body": "Laparoscopic appendectomy performed successfully. No complications. Discharged day 2 post-op.", "days_ago": 365},
        ],
        "relatives": [
            {"full_name": "Mariam Al-Zoubi", "relationship": "parent",  "phone": "+962796002001", "national_id": "7002345678"},
            {"full_name": "Sami Al-Zoubi",   "relationship": "sibling", "phone": "+962796002002", "national_id": "9302345679"},
        ],
    },
    {
        "national_id": "7803456789",
        "full_name_en": "Khalid Mansour",
        "full_name_ar": "خالد منصور",
        "dob": date(1978, 11, 5),
        "blood_type": "B+",
        "sex": "M",
        "governorate": "Zarqa",
        "hospital_idx": 5,
        "history": [
            {"kind": "diagnosis",  "title": "Essential Hypertension",          "body": "BP consistently above 140/90 mmHg. Lifestyle modifications and medication initiated.", "days_ago": 365},
            {"kind": "diagnosis",  "title": "Dyslipidemia",                    "body": "Total cholesterol 245 mg/dL, LDL 162 mg/dL, HDL 38 mg/dL. Statin therapy started.", "days_ago": 360},
            {"kind": "medication", "title": "Amlodipine 5mg",                  "body": "Once daily for hypertension management. Monitor BP weekly.", "days_ago": 365},
            {"kind": "medication", "title": "Atorvastatin 20mg",               "body": "Once daily at bedtime for dyslipidemia. Check LFTs at 3 months.", "days_ago": 360},
            {"kind": "lab_result", "title": "Lipid Panel",                     "body": "Total cholesterol 245, LDL 162, HDL 38, triglycerides 220 mg/dL.", "days_ago": 360},
            {"kind": "lab_result", "title": "Lipid Panel Follow-up",           "body": "LDL reduced to 98 mg/dL. Continue current therapy.", "days_ago": 90},
            {"kind": "radiology",  "title": "Echocardiogram",                  "body": "EF 60%. Mild left ventricular hypertrophy. No wall motion abnormalities.", "days_ago": 200},
        ],
        "relatives": [
            {"full_name": "Rima Mansour",    "relationship": "spouse",  "phone": "+962797003001", "national_id": "8303456790"},
            {"full_name": "Yousef Mansour",  "relationship": "child",   "phone": "+962797003002", "national_id": "0503456791"},
            {"full_name": "Nadia Mansour",   "relationship": "child",   "phone": "+962797003003", "national_id": "0703456792"},
        ],
    },
    {
        "national_id": "9004567890",
        "full_name_en": "Sara Al-Haddad",
        "full_name_ar": "سارة الحداد",
        "dob": date(1990, 4, 18),
        "blood_type": "AB+",
        "sex": "F",
        "governorate": "Amman",
        "hospital_idx": 2,
        "history": [
            {"kind": "diagnosis",  "title": "Hypothyroidism",                  "body": "TSH 8.4 mIU/L, Free T4 0.6 ng/dL. Started on levothyroxine replacement.", "days_ago": 240},
            {"kind": "medication", "title": "Levothyroxine 50mcg",             "body": "Once daily on empty stomach 30 min before breakfast. Recheck TSH in 6 weeks.", "days_ago": 240},
            {"kind": "lab_result", "title": "Thyroid Function Tests",          "body": "TSH 8.4, Free T4 0.6, Free T3 2.8. Consistent with primary hypothyroidism.", "days_ago": 240},
            {"kind": "lab_result", "title": "Thyroid Function Follow-up",      "body": "TSH normalized to 2.1 mIU/L. Maintain current dose.", "days_ago": 100},
            {"kind": "lab_result", "title": "Comprehensive Metabolic Panel",   "body": "Glucose 88, BUN 14, Creatinine 0.8, Na 138, K 4.1. All normal.", "days_ago": 100},
        ],
        "relatives": [
            {"full_name": "Bassam Al-Haddad",  "relationship": "spouse",  "phone": "+962798004001", "national_id": "8604567891"},
            {"full_name": "Leila Al-Haddad",   "relationship": "parent",  "phone": "+962798004002", "national_id": "6204567892"},
        ],
    },
    {
        "national_id": "8505678901",
        "full_name_en": "Mohammad Al-Najjar",
        "full_name_ar": "محمد النجار",
        "dob": date(1985, 9, 30),
        "blood_type": "O-",
        "sex": "M",
        "governorate": "Amman",
        "hospital_idx": 1,
        "history": [
            {"kind": "diagnosis",  "title": "Chronic Kidney Disease Stage 2",  "body": "eGFR 72 mL/min/1.73m². Proteinuria 350 mg/24h. Nephrology referral made.", "days_ago": 300},
            {"kind": "diagnosis",  "title": "Hypertension secondary to CKD",  "body": "BP 148/94 mmHg. ACE inhibitor initiated for renoprotection.", "days_ago": 295},
            {"kind": "medication", "title": "Lisinopril 10mg",                 "body": "Once daily. Monitor creatinine and potassium at 2 weeks.", "days_ago": 295},
            {"kind": "lab_result", "title": "Renal Function Tests",            "body": "Creatinine 1.4 mg/dL, BUN 22, eGFR 72, urine protein 350 mg/24h.", "days_ago": 300},
            {"kind": "lab_result", "title": "Renal Function Follow-up",        "body": "Creatinine stable at 1.3, eGFR 75. Proteinuria reduced to 180 mg/24h.", "days_ago": 120},
            {"kind": "radiology",  "title": "Renal Ultrasound",                "body": "Bilateral kidneys normal in size. Increased cortical echogenicity bilaterally. No hydronephrosis.", "days_ago": 280},
        ],
        "relatives": [
            {"full_name": "Huda Al-Najjar",   "relationship": "spouse",  "phone": "+962799005001", "national_id": "8905678902"},
            {"full_name": "Ziad Al-Najjar",   "relationship": "sibling", "phone": "+962799005002", "national_id": "8805678903"},
        ],
    },
    {
        "national_id": "9206789012",
        "full_name_en": "Rana Barakat",
        "full_name_ar": "رنا بركات",
        "dob": date(1992, 1, 8),
        "blood_type": "A-",
        "sex": "F",
        "governorate": "Irbid",
        "hospital_idx": 4,
        "history": [
            {"kind": "diagnosis",  "title": "Asthma — Moderate Persistent",   "body": "FEV1 68% predicted. Inhaled corticosteroid + LABA prescribed.", "days_ago": 150},
            {"kind": "medication", "title": "Fluticasone/Salmeterol 250/25mcg","body": "Two puffs twice daily. Carry salbutamol rescue inhaler at all times.", "days_ago": 150},
            {"kind": "medication", "title": "Salbutamol 100mcg MDI",           "body": "As needed for breakthrough symptoms. No more than 4 times per day.", "days_ago": 150},
            {"kind": "lab_result", "title": "Pulmonary Function Tests",        "body": "FVC 3.2L (85%), FEV1 2.1L (68%), FEV1/FVC 0.66. Moderate obstructive pattern.", "days_ago": 150},
            {"kind": "radiology",  "title": "Chest CT — High Resolution",     "body": "Bilateral air trapping on expiratory images. Mild bronchial wall thickening. No consolidation.", "days_ago": 140},
        ],
        "relatives": [
            {"full_name": "Nasser Barakat",  "relationship": "parent",  "phone": "+962796006001", "national_id": "6506789013"},
            {"full_name": "Lina Barakat",    "relationship": "sibling", "phone": "+962796006002", "national_id": "9406789014"},
        ],
    },
    {
        "national_id": "7507890123",
        "full_name_en": "Tariq Al-Omari",
        "full_name_ar": "طارق العمري",
        "dob": date(1975, 6, 12),
        "blood_type": "B-",
        "sex": "M",
        "governorate": "Amman",
        "hospital_idx": 6,
        "history": [
            {"kind": "diagnosis",  "title": "Ischemic Heart Disease",          "body": "STEMI treated with primary PCI to LAD. Drug-eluting stent placed.", "days_ago": 400},
            {"kind": "surgery",    "title": "Percutaneous Coronary Intervention","body": "Primary PCI to proximal LAD. 3.5x28mm Xience stent deployed. TIMI 3 flow achieved.", "days_ago": 400},
            {"kind": "medication", "title": "Aspirin 100mg + Clopidogrel 75mg","body": "Dual antiplatelet therapy. Continue for minimum 12 months post-stent.", "days_ago": 400},
            {"kind": "medication", "title": "Bisoprolol 5mg",                  "body": "Once daily. Target HR < 70 bpm. Do not discontinue abruptly.", "days_ago": 398},
            {"kind": "lab_result", "title": "Cardiac Enzymes",                 "body": "Troponin I peak 18.4 ng/mL. CK-MB 210 U/L. Consistent with significant myocardial injury.", "days_ago": 400},
            {"kind": "lab_result", "title": "Lipid Panel Post-MI",             "body": "Total cholesterol 220, LDL 138, HDL 35, Trig 190. High-dose statin initiated.", "days_ago": 398},
            {"kind": "radiology",  "title": "Stress Echocardiogram",           "body": "EF 48%. Hypokinesis of anterior wall. No new wall motion abnormalities at low workload.", "days_ago": 180},
        ],
        "relatives": [
            {"full_name": "Suha Al-Omari",    "relationship": "spouse",  "phone": "+962795007001", "national_id": "7807890124"},
            {"full_name": "Kareem Al-Omari",  "relationship": "child",   "phone": "+962795007002", "national_id": "0207890125"},
        ],
    },
    {
        "national_id": "8808901234",
        "full_name_en": "Dina Al-Masri",
        "full_name_ar": "دينا المصري",
        "dob": date(1988, 12, 27),
        "blood_type": "AB-",
        "sex": "F",
        "governorate": "Karak",
        "hospital_idx": 7,
        "history": [
            {"kind": "diagnosis",  "title": "Rheumatoid Arthritis",            "body": "Anti-CCP positive (>250 U/mL). RF positive. Symmetrical small joint involvement.", "days_ago": 500},
            {"kind": "medication", "title": "Methotrexate 15mg weekly",        "body": "Once weekly with folic acid 5mg (day after MTX). Monitor CBC and LFTs monthly.", "days_ago": 495},
            {"kind": "medication", "title": "Hydroxychloroquine 200mg",        "body": "Twice daily. Baseline ophthalmology exam completed. Annual eye check required.", "days_ago": 495},
            {"kind": "lab_result", "title": "Rheumatoid Factor & Anti-CCP",   "body": "RF 120 IU/mL (high positive), Anti-CCP >250 U/mL. ESR 78 mm/h, CRP 42 mg/L.", "days_ago": 500},
            {"kind": "lab_result", "title": "CBC & LFTs on MTX",              "body": "WBC 5.8, normal differential. ALT 32, AST 28. Satisfactory MTX monitoring.", "days_ago": 60},
            {"kind": "radiology",  "title": "Hand X-Ray Bilateral",           "body": "Early periarticular osteopenia in MCPs. No erosions yet. Consistent with early RA.", "days_ago": 480},
        ],
        "relatives": [
            {"full_name": "Walid Al-Masri",  "relationship": "spouse",  "phone": "+962797008001", "national_id": "8508901235"},
            {"full_name": "Samir Al-Masri",  "relationship": "parent",  "phone": "+962797008002", "national_id": "6108901236"},
            {"full_name": "Hala Al-Masri",   "relationship": "sibling", "phone": "+962797008003", "national_id": "9108901237"},
        ],
    },
    {
        "national_id": "8009012345",
        "full_name_en": "Yusuf Al-Qasim",
        "full_name_ar": "يوسف القاسم",
        "dob": date(1980, 8, 3),
        "blood_type": "O+",
        "sex": "M",
        "governorate": "Amman",
        "hospital_idx": 0,
        "history": [
            {"kind": "diagnosis",  "title": "Chronic Hepatitis B",             "body": "HBsAg positive >6 months. HBV DNA 8,200 IU/mL. ALT mildly elevated. Antiviral initiated.", "days_ago": 700},
            {"kind": "medication", "title": "Tenofovir Disoproxil 300mg",      "body": "Once daily. Monitor HBV DNA and LFTs every 3 months. Renal function annually.", "days_ago": 695},
            {"kind": "lab_result", "title": "Hepatitis B Serology",            "body": "HBsAg+, HBeAg+, Anti-HBe-, HBV DNA 8200 IU/mL. ALT 68 U/L, AST 52 U/L.", "days_ago": 700},
            {"kind": "lab_result", "title": "HBV DNA Follow-up 6 months",     "body": "HBV DNA undetectable (<10 IU/mL). ALT normalized to 28 U/L. Excellent virological response.", "days_ago": 400},
            {"kind": "lab_result", "title": "Alpha-Fetoprotein Surveillance",  "body": "AFP 3.2 ng/mL (normal). Liver ultrasound: no focal lesions. Continue 6-monthly surveillance.", "days_ago": 180},
            {"kind": "radiology",  "title": "Liver Ultrasound",                "body": "Liver echogenicity mildly increased. No focal lesions. Spleen 11cm. No ascites.", "days_ago": 180},
        ],
        "relatives": [
            {"full_name": "Mona Al-Qasim",   "relationship": "spouse",  "phone": "+962798009001", "national_id": "8309012346"},
            {"full_name": "Adam Al-Qasim",   "relationship": "child",   "phone": "+962798009002", "national_id": "0909012347"},
        ],
    },
    {
        "national_id": "9710123456",
        "full_name_en": "Hana Bisharat",
        "full_name_ar": "هناء بشارات",
        "dob": date(1997, 2, 14),
        "blood_type": "A+",
        "sex": "F",
        "governorate": "Irbid",
        "hospital_idx": 3,
        "history": [
            {"kind": "diagnosis",  "title": "Polycystic Ovary Syndrome",       "body": "Rotterdam criteria met: oligomenorrhea, clinical hyperandrogenism, polycystic ovaries on USS.", "days_ago": 200},
            {"kind": "medication", "title": "Metformin 1000mg",                "body": "Twice daily with meals for insulin sensitization in PCOS. Gradual dose titration.", "days_ago": 195},
            {"kind": "lab_result", "title": "Hormonal Panel",                  "body": "LH 12.4 IU/L, FSH 4.8 IU/L, LH:FSH ratio 2.6. Testosterone 72 ng/dL (elevated). DHEAS mildly elevated.", "days_ago": 200},
            {"kind": "lab_result", "title": "Fasting Insulin & Glucose",       "body": "Fasting glucose 95 mg/dL, fasting insulin 18 mIU/L, HOMA-IR 4.2 (insulin resistance present).", "days_ago": 200},
            {"kind": "radiology",  "title": "Pelvic Ultrasound",               "body": "Right ovary 14cc, left ovary 13cc. >12 follicles per ovary measuring 2-9mm. Polycystic morphology confirmed.", "days_ago": 198},
        ],
        "relatives": [
            {"full_name": "Fawzi Bisharat",   "relationship": "parent",  "phone": "+962796010001", "national_id": "6810123457"},
            {"full_name": "Rula Bisharat",    "relationship": "parent",  "phone": "+962796010002", "national_id": "7010123458"},
            {"full_name": "Samer Bisharat",   "relationship": "sibling", "phone": "+962796010003", "national_id": "0010123459"},
        ],
    },
]


class Command(BaseCommand):
    help = "Seed demo data: hospitals, doctors, lab techs, and 10 patients with full records."

    def handle(self, *args, **options):  # pylint: disable=too-many-statements
        self.stdout.write(self.style.MIGRATE_HEADING("\n=== JUMP Demo Seed ===\n"))

        # ── Hospitals ────────────────────────────────────────────────────────
        self.stdout.write("Creating hospitals…")
        hospitals = []
        for data in HOSPITALS:
            h, created = Hospital.objects.get_or_create(
                name_en=data["name_en"],
                defaults=data,
            )
            hospitals.append(h)
            status = "created" if created else "exists"
            self.stdout.write(f"  [{status}] {h.name_en}")

        # ── Doctors ──────────────────────────────────────────────────────────
        self.stdout.write("\nCreating doctors…")
        doctors = []
        for data in DOCTORS:
            hospital = hospitals[data["hospital_idx"]]
            user, created = User.objects.get_or_create(
                email=data["email"],
                defaults={
                    "full_name": data["full_name"],
                    "role": "DOCTOR",
                    "hospital": hospital,
                },
            )
            if created:
                user.set_password(DEMO_PASSWORD)
                user.save()
            doctors.append(user)
            status = "created" if created else "exists"
            self.stdout.write(f"  [{status}] {user.full_name} @ {hospital.name_en}")

        # ── Lab Techs ────────────────────────────────────────────────────────
        self.stdout.write("\nCreating lab techs…")
        for data in LAB_TECHS:
            hospital = hospitals[data["hospital_idx"]]
            user, created = User.objects.get_or_create(
                email=data["email"],
                defaults={
                    "full_name": data["full_name"],
                    "role": "LAB_TECH",
                    "hospital": hospital,
                },
            )
            if created:
                user.set_password(DEMO_PASSWORD)
                user.save()
            status = "created" if created else "exists"
            self.stdout.write(f"  [{status}] {user.full_name} @ {hospital.name_en}")

        # ── Hospital readiness + blood supply snapshots ───────────────────────
        self.stdout.write("\nCreating hospital readiness / blood-supply snapshots…")
        for hospital in hospitals:
            if HospitalReadinessSnapshot.objects.filter(hospital=hospital).exists():
                self.stdout.write(f"  [exists] {hospital.name_en}")
                continue
            blood_supply = {bt: random.randint(2, 28) for bt in BLOOD_TYPES}
            HospitalReadinessSnapshot.objects.create(
                hospital=hospital,
                icu_beds_available=random.randint(0, 12),
                surgical_team_available=random.choice([True, True, False]),
                blood_supply=blood_supply,
            )
            self.stdout.write(f"  [created] {hospital.name_en}")

        # ── Demo patient accounts (3 accounts across different hospitals) ───
        self.stdout.write("\nCreating patient accounts…")
        PATIENT_USERS = [
            {
                "email": "patient@jump.jo",
                "full_name": "Ahmed Al-Rashid",
                "links_national_id": "9801234567",   # Amman / Jordan University Hospital
            },
            {
                "email": "patient2@jump.jo",
                "full_name": "Layla Al-Zoubi",
                "links_national_id": "9502345678",   # Irbid / King Abdullah University Hospital
            },
            {
                "email": "patient3@jump.jo",
                "full_name": "Tariq Al-Omari",
                "links_national_id": "7507890123",   # Amman / Prince Hamzah Hospital
            },
        ]
        patient_user_map = {}   # national_id -> User
        for pu in PATIENT_USERS:
            u, created = User.objects.get_or_create(
                email=pu["email"],
                defaults={"full_name": pu["full_name"], "role": "PATIENT"},
            )
            if created:
                u.set_password(DEMO_PASSWORD)
                u.save()
            patient_user_map[pu["links_national_id"]] = u
            status = "created" if created else "exists"
            self.stdout.write(f"  [{status}] {pu['email']}")

        # ── Patients ─────────────────────────────────────────────────────────
        self.stdout.write("\nCreating patients…")

        for data in PATIENTS_DATA:
            hospital = hospitals[data["hospital_idx"]]
            doctor = doctors[data["hospital_idx"] % len(doctors)]

            linked_user = patient_user_map.get(data["national_id"])

            patient, created = Patient.objects.get_or_create(
                national_id=data["national_id"],
                defaults={
                    "user": linked_user,
                    "full_name_en": data["full_name_en"],
                    "full_name_ar": data["full_name_ar"],
                    "dob": data["dob"],
                    "blood_type": data["blood_type"],
                    "sex": data["sex"],
                    "governorate": data["governorate"],
                    "hospital": hospital,
                    "registered_by": doctor,
                },
            )

            # Backfill user link if patient already existed but wasn't linked
            if not created and linked_user and not patient.user:
                patient.user = linked_user
                patient.save()

            status = "created" if created else "exists"
            link_note = f" -> {linked_user.email}" if linked_user else ""
            self.stdout.write(f"  [{status}] {patient.full_name_en} ({patient.national_id}){link_note}")

            if created:
                # History entries
                for entry in data["history"]:
                    recorded_at = timezone.now() - timedelta(days=entry["days_ago"])
                    MedicalHistoryEntry.objects.create(
                        patient=patient,
                        kind=entry["kind"],
                        title=entry["title"],
                        body=entry["body"],
                        recorded_at=recorded_at,
                        recorded_by=doctor,
                    )
                self.stdout.write(f"    + {len(data['history'])} history entries")

                # Relatives
                for rel in data["relatives"]:
                    Relative.objects.get_or_create(
                        patient=patient,
                        national_id=rel["national_id"],
                        defaults={
                            "full_name": rel["full_name"],
                            "relationship": rel["relationship"],
                            "phone": rel["phone"],
                        },
                    )
                self.stdout.write(f"    + {len(data['relatives'])} relatives")

        self.stdout.write(self.style.SUCCESS("\n=== Seed complete ==="))
        self.stdout.write("\nDemo credentials (all use password: JumpDemo!2026)")
        self.stdout.write("  Doctors:    dr.omar@jump.jo … dr.nadia@jump.jo")
        self.stdout.write("  Lab techs:  lab.ali@jump.jo … lab.rana@jump.jo")
        self.stdout.write("  Patient 1:  patient@jump.jo   -> Ahmed Al-Rashid  (Amman, Diabetes)")
        self.stdout.write("  Patient 2:  patient2@jump.jo  -> Layla Al-Zoubi   (Irbid, Anemia)")
        self.stdout.write("  Patient 3:  patient3@jump.jo  -> Tariq Al-Omari   (Amman, Cardiac)")

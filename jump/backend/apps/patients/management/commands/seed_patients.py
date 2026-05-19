"""
Management command: seed_patients
Generates 2000 synthetic Jordanian patients with realistic medical history.

Usage:
    python manage.py seed_patients           # creates 2000 patients
    python manage.py seed_patients --count 500  # creates 500 patients
    python manage.py seed_patients --clear   # deletes generated patients first

Safe to re-run — skips patients whose national_id already exists.
Does NOT touch the 10 demo patients created by seed_demo.
"""

import random
from datetime import date, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.accounts.models import Hospital
from apps.patients.models import Patient, MedicalHistoryEntry

# ── Jordanian name pools ──────────────────────────────────────────────────────

MALE_FIRST = [
    "Mohammad", "Ahmad", "Omar", "Khalid", "Ibrahim", "Yousef", "Tariq",
    "Waleed", "Faris", "Ziad", "Samir", "Eyad", "Rami", "Nasser", "Bilal",
    "Samer", "Ayman", "Hani", "Wissam", "Majed", "Anas", "Raed", "Bassam",
    "Imad", "Kareem", "Layth", "Murad", "Saleh", "Tamer", "Usama",
]

FEMALE_FIRST = [
    "Layla", "Hala", "Sara", "Lubna", "Rima", "Dina", "Maya", "Ruba",
    "Rana", "Hana", "Nadia", "Sana", "Lina", "Mona", "Nour", "Randa",
    "Abeer", "Amal", "Dalia", "Farah", "Ghada", "Iman", "Lama", "Maha",
    "Nadia", "Reem", "Samia", "Wafa", "Yasmin", "Zeina",
]

SURNAMES = [
    "Al-Rashid", "Al-Khalidi", "Al-Zoubi", "Al-Masri", "Al-Farsi",
    "Al-Khateeb", "Abu-Ghazaleh", "Hijazi", "Obeidat", "Hassan",
    "Al-Rabadi", "Tameh", "Barakat", "Haddad", "Mansour", "Nasser",
    "Qasim", "Issa", "Hamdan", "Saleh", "Tawfiq", "Nassar", "Kamal",
    "Yousef", "Bisharat", "Al-Masri", "Marzouq", "Al-Omoush", "Najjar",
    "Batayneh", "Dmour", "Tarawneh", "Majali", "Bani-Hani", "Al-Omari",
    "Shraideh", "Rawashdeh", "Arabiyat", "Khasawneh", "Momani",
]

ARABIC_MALE_FIRST = [
    "محمد", "أحمد", "عمر", "خالد", "إبراهيم", "يوسف", "طارق",
    "وليد", "فارس", "زياد", "سامر", "إياد", "رامي", "ناصر", "بلال",
]

ARABIC_FEMALE_FIRST = [
    "ليلى", "هلا", "سارة", "لبنى", "ريما", "دينا", "مايا", "ربى",
    "رنا", "هناء", "نادية", "سناء", "لينا", "منى", "نور",
]

ARABIC_SURNAMES = [
    "الرشيد", "الخالدي", "الزعبي", "المصري", "الفارسي",
    "الخطيب", "أبو غزالة", "حجازي", "عبيدات", "حسن",
    "الربابعة", "تامح", "بركات", "حداد", "منصور",
]

GOVERNORATES = [
    "Amman", "Amman", "Amman", "Amman",
    "Zarqa", "Zarqa",
    "Irbid", "Irbid",
    "Aqaba", "Karak", "Mafraq", "Madaba", "Jerash", "Ajloun", "Balqa",
]

BLOOD_TYPES = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
BLOOD_TYPE_WEIGHTS = [34, 6, 10, 2, 4, 1, 38, 7]

# Mapped to the project's actual DONOR_PATIENT_STATUS choices.
# Original prompt used "under_evaluation" and "potential_donor", which are not
# valid choices in apps/common/donor_status.py — mapped to the closest real
# values so the seeded rows render correctly in the donor-pathway UI.
DONOR_STATUSES = [
    "admitted", "admitted", "admitted", "admitted",
    "admitted", "potential_donor_flagged", "admitted",
]

# ── Medical history templates ─────────────────────────────────────────────────

KIDNEY_DIAGNOSES = [
    ("Chronic Kidney Disease Stage 3a",
     "eGFR 45–59 mL/min/1.73m². Patient referred for nephrology follow-up. "
     "Dietary counselling initiated. Blood pressure target <130/80 mmHg."),
    ("Chronic Kidney Disease Stage 3b",
     "eGFR 30–44 mL/min/1.73m². ACE inhibitor therapy commenced. "
     "Electrolyte monitoring every 3 months."),
    ("Chronic Kidney Disease Stage 4",
     "eGFR 15–29 mL/min/1.73m². Renal replacement therapy planning initiated. "
     "Transplant evaluation referral submitted to JCOTD."),
    ("Nephrotic Syndrome",
     "Proteinuria >3.5 g/day. Serum albumin 2.1 g/dL. "
     "Oedema present. Prednisolone 1 mg/kg/day initiated."),
    ("Diabetic Nephropathy",
     "HbA1c 9.2%. Microalbuminuria 180 mg/g creatinine. "
     "ARB therapy started. Endocrinology co-management."),
    ("Hypertensive Nephropathy",
     "BP 158/96 mmHg at presentation. Creatinine 1.8 mg/dL. "
     "Three-drug antihypertensive regimen initiated."),
    ("IgA Nephropathy",
     "Biopsy-confirmed. Haematuria and proteinuria. "
     "Fish oil supplementation and ACE inhibitor commenced."),
    ("Renal Calculi",
     "Right ureteric stone 6mm on CT KUB. "
     "Tamsulosin prescribed. Urology referral placed."),
    ("Simple Renal Cyst",
     "Bosniak category I, 3.2 cm right kidney. No intervention required. "
     "Repeat ultrasound in 12 months."),
    ("Hydronephrosis Grade II",
     "Right collecting system dilation secondary to ureteral stricture. "
     "Urology consultation arranged."),
]

LIVER_DIAGNOSES = [
    ("Non-Alcoholic Fatty Liver Disease Grade 2",
     "Hepatic steatosis grade 2 on ultrasound. ALT 72 U/L. BMI 33. "
     "Weight loss target 10% body weight. Dietary referral made."),
    ("Liver Cirrhosis Child-Pugh B",
     "MELD-Na 18. Portal hypertension on imaging. "
     "Splenomegaly noted. Varices screening endoscopy scheduled."),
    ("Hepatitis B — Chronic Active",
     "HBsAg positive >6 months. HBV DNA 45,000 IU/mL. "
     "Tenofovir 300 mg/day commenced. Hepatology follow-up monthly."),
    ("Hepatitis C — Genotype 1b",
     "Viral load 1.2 million IU/mL. Sofosbuvir/ledipasvir 12-week course started. "
     "SVR testing at week 12 post-treatment."),
    ("Autoimmune Hepatitis",
     "ANA positive 1:640. Liver biopsy: interface hepatitis. "
     "Prednisolone and azathioprine commenced."),
    ("Primary Biliary Cholangitis",
     "ALP 380 U/L. Anti-mitochondrial antibody positive. "
     "Ursodeoxycholic acid 15 mg/kg/day started."),
    ("Hepatocellular Carcinoma — Early Stage",
     "2.1 cm arterially enhancing lesion right lobe. "
     "BCLC stage A. MDT referral for resection vs ablation."),
    ("Non-Alcoholic Steatohepatitis",
     "Biopsy NAS score 5. Fibrosis stage F2. "
     "Intensive lifestyle modification programme enrolled."),
    ("Hepatic Haemangioma",
     "1.8 cm hyperechoic lesion segment VI. Stable on MRI. "
     "No intervention required. Annual imaging follow-up."),
    ("Portal Hypertension",
     "Portal vein diameter 16 mm. Velocity 9 cm/s. "
     "Spleen 15 cm. Non-selective beta-blocker commenced."),
]

OTHER_DIAGNOSES = [
    ("Type 2 Diabetes Mellitus",
     "HbA1c 8.4%. Metformin 1000 mg BD. Dietary education provided. "
     "Annual diabetic foot and eye review."),
    ("Essential Hypertension",
     "BP 152/94 mmHg. Amlodipine 5 mg commenced. "
     "Ambulatory BP monitoring requested."),
    ("Anaemia of Chronic Disease",
     "Hb 9.8 g/dL. Ferritin 320 ng/mL. Iron saturation 12%. "
     "IV iron sucrose course initiated."),
    ("Hypothyroidism",
     "TSH 8.2 mIU/L. Free T4 0.7 ng/dL. "
     "Levothyroxine 50 mcg commenced. Repeat TFTs in 6 weeks."),
    ("Dyslipidaemia",
     "LDL 4.2 mmol/L. Total cholesterol 6.8 mmol/L. "
     "Atorvastatin 40 mg nocte. Lifestyle advice given."),
]

LAB_RESULTS = [
    ("Renal Function Panel",
     "Creatinine {cr} mg/dL · BUN {bun} mg/dL · eGFR {egfr} mL/min/1.73m² · "
     "Potassium {k} mEq/L · Bicarbonate {hco3} mEq/L"),
    ("Liver Function Tests",
     "ALT {alt} U/L · AST {ast} U/L · ALP {alp} U/L · "
     "Total bilirubin {bili} mg/dL · Albumin {alb} g/dL · INR {inr}"),
    ("Full Blood Count",
     "Hb {hb} g/dL · WBC {wbc} ×10⁹/L · Platelets {plt} ×10⁹/L · "
     "MCV {mcv} fL"),
    ("HbA1c",
     "HbA1c {hba1c}% · Fasting glucose {fg} mmol/L"),
    ("Urine Albumin-Creatinine Ratio",
     "uACR {uacr} mg/g · Urine protein {uprot} mg/day"),
]


def rand_lab_result():
    template = random.choice(LAB_RESULTS)
    title, body_tmpl = template
    body = body_tmpl.format(
        cr=round(random.uniform(0.7, 4.0), 1),
        bun=random.randint(8, 60),
        egfr=random.randint(10, 95),
        k=round(random.uniform(3.2, 6.2), 1),
        hco3=random.randint(14, 28),
        alt=random.randint(12, 180),
        ast=random.randint(10, 150),
        alp=random.randint(35, 320),
        bili=round(random.uniform(0.3, 4.5), 1),
        alb=round(random.uniform(2.0, 4.8), 1),
        inr=round(random.uniform(0.9, 2.8), 1),
        hb=round(random.uniform(7.5, 15.5), 1),
        wbc=round(random.uniform(3.5, 12.0), 1),
        plt=random.randint(60, 420),
        mcv=random.randint(68, 102),
        hba1c=round(random.uniform(5.2, 11.5), 1),
        fg=round(random.uniform(4.5, 14.0), 1),
        uacr=random.randint(5, 800),
        uprot=random.randint(80, 3500),
    )
    return title, body


def rand_dob(min_age=18, max_age=80):
    today = date.today()
    days = random.randint(min_age * 365, max_age * 365)
    return today - timedelta(days=days)


def rand_national_id(used_ids: set) -> str:
    while True:
        nid = str(random.randint(9_000_000_000, 9_999_999_999))
        if nid not in used_ids:
            used_ids.add(nid)
            return nid


PRESERVED_DEMO_IDS = [
    "9801234567", "9802345678", "9803456789", "9804567890",
    "9805678901", "9806789012", "9807890123", "9808901234",
    "9809012345", "9800123456",
]


class Command(BaseCommand):
    help = "Seed 2000 synthetic Jordanian patients with medical history."

    def add_arguments(self, parser):
        parser.add_argument(
            "--count", type=int, default=2000,
            help="Number of patients to create (default: 2000)",
        )
        parser.add_argument(
            "--clear", action="store_true",
            help="Delete previously seeded synthetic patients before re-seeding.",
        )

    def handle(self, *args, **options):  # pylint: disable=too-many-statements
        count = options["count"]

        if options["clear"]:
            deleted, _ = Patient.objects.filter(
                national_id__startswith="9"
            ).exclude(
                national_id__in=PRESERVED_DEMO_IDS
            ).delete()
            self.stdout.write(self.style.WARNING(f"Deleted {deleted} previously seeded patients."))

        hospitals = list(Hospital.objects.all())
        if not hospitals:
            self.stderr.write(
                "No hospitals found. Run `python manage.py seed_demo` first to create hospitals."
            )
            return

        existing_ids: set = set(Patient.objects.values_list("national_id", flat=True))
        created_count = 0
        skipped_count = 0

        kidney_pool = KIDNEY_DIAGNOSES * 10
        liver_pool = LIVER_DIAGNOSES * 10
        other_pool = OTHER_DIAGNOSES * 10

        for _i in range(count):
            sex = random.choice(["M", "F"])
            if sex == "M":
                first_en = random.choice(MALE_FIRST)
                first_ar = random.choice(ARABIC_MALE_FIRST)
            else:
                first_en = random.choice(FEMALE_FIRST)
                first_ar = random.choice(ARABIC_FEMALE_FIRST)

            surname_en = random.choice(SURNAMES)
            surname_ar = random.choice(ARABIC_SURNAMES)

            full_name_en = f"{first_en} {surname_en}"
            full_name_ar = f"{first_ar} {surname_ar}"

            nid = rand_national_id(existing_ids)
            dob = rand_dob()
            blood_type = random.choices(BLOOD_TYPES, weights=BLOOD_TYPE_WEIGHTS)[0]
            governorate = random.choice(GOVERNORATES)
            hospital = random.choice(hospitals)
            donor_status = random.choice(DONOR_STATUSES)

            patient, created = Patient.objects.get_or_create(
                national_id=nid,
                defaults={
                    "full_name_en": full_name_en,
                    "full_name_ar": full_name_ar,
                    "dob": dob,
                    "blood_type": blood_type,
                    "sex": sex,
                    "governorate": governorate,
                    "hospital": hospital,
                    "donor_status": donor_status,
                },
            )

            if not created:
                skipped_count += 1
                continue

            created_count += 1

            roll = random.random()
            if roll < 0.60:
                primary_diag = random.choice(kidney_pool)
            elif roll < 0.90:
                primary_diag = random.choice(liver_pool)
            else:
                primary_diag = random.choice(other_pool)

            diag_title, diag_body = primary_diag
            base_date = timezone.now() - timedelta(days=random.randint(30, 730))

            MedicalHistoryEntry.objects.create(
                patient=patient,
                kind="diagnosis",
                title=diag_title,
                body=diag_body,
                recorded_at=base_date,
            )

            for j in range(random.randint(1, 3)):
                lab_title, lab_body = rand_lab_result()
                MedicalHistoryEntry.objects.create(
                    patient=patient,
                    kind="lab_result",
                    title=lab_title,
                    body=lab_body,
                    recorded_at=base_date + timedelta(days=random.randint(1, 60) * (j + 1)),
                )

            if random.random() < 0.5:
                comorbidity = random.choice(OTHER_DIAGNOSES)
                MedicalHistoryEntry.objects.create(
                    patient=patient,
                    kind="diagnosis",
                    title=comorbidity[0],
                    body=comorbidity[1],
                    recorded_at=base_date + timedelta(days=random.randint(10, 90)),
                )

            if created_count % 100 == 0:
                self.stdout.write(f"  Created {created_count} patients…")

        self.stdout.write(self.style.SUCCESS(
            f"\nDone. Created {created_count} patients, skipped {skipped_count} (already existed)."
        ))
        self.stdout.write(
            f"Total patients in DB: {Patient.objects.count()}"
        )

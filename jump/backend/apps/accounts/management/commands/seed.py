"""Seed JUMP with demo data so the app is fully demoable on first run."""

import random
from datetime import date, datetime, timedelta, timezone as dt_tz

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Hospital, User
from apps.patients.models import Patient, MedicalHistoryEntry
from apps.records.models import OrganViabilityAssessment
from apps.coordination.models import (
    Donor, WaitingListEntry, Match, FamilyConsentPackage, TransplantReadinessScore,
)
from apps.surveillance.models import (
    Governorate, HospitalReadinessSnapshot, OrganUtilizationStat,
    WaitingListMortality, OutbreakAlert,
)
from apps.portal.models import DonorRegistration, PortalFAQ


# Twelve Jordanian governorates with rough centroids
GOVERNORATES = [
    ("Amman",      "عمّان",     31.95, 35.93),
    ("Irbid",      "إربد",      32.55, 35.85),
    ("Zarqa",      "الزرقاء",   32.07, 36.09),
    ("Aqaba",      "العقبة",    29.53, 35.00),
    ("Mafraq",     "المفرق",    32.34, 36.21),
    ("Balqa",      "البلقاء",   32.04, 35.73),
    ("Karak",      "الكرك",     31.18, 35.70),
    ("Madaba",     "مادبا",     31.72, 35.79),
    ("Jerash",     "جرش",       32.27, 35.89),
    ("Ajloun",     "عجلون",     32.33, 35.75),
    ("Tafilah",    "الطفيلة",    30.83, 35.61),
    ("Ma'an",      "معان",      30.19, 35.73),
]

HOSPITALS = [
    ("King Hussein Medical Center",      "مدينة الحسين الطبية",        "Amman",  True,  31.96, 35.86),
    ("Jordan University Hospital",       "مستشفى الجامعة الأردنية",   "Amman",  True,  31.99, 35.87),
    ("King Abdullah University Hospital","مستشفى الملك عبدالله الجامعي","Irbid",  True,  32.49, 35.97),
    ("Prince Hashem Hospital",           "مستشفى الأمير هاشم",         "Aqaba",  False, 29.53, 35.00),
    ("Zarqa Government Hospital",        "مستشفى الزرقاء الحكومي",     "Zarqa",  True,  32.07, 36.09),
    ("Madaba Public Hospital",           "مستشفى مادبا الحكومي",       "Madaba", False, 31.72, 35.79),
]

DEMO_USERS = [
    # The three demo accounts that match the credentials shown in the README
    # and on the login screen. These never change.
    ("doctor@jump.jo", "Dr. Layla Haddad",   "DOCTOR",   0),
    ("lab@jump.jo",    "Tech Omar Tarawneh", "LAB_TECH", 0),
    ("moh@jump.jo",    "Coord. Rania Saleh", "MOH",      None),
]

# Additional realistic staff so the MoH "Users" page reflects a true national
# transplant network — clinicians and lab techs at each authorized hospital,
# plus a small MoH coordination team. All accounts share DEMO_PASSWORD.
EXTRA_STAFF = [
    # Dr. <name>, role, hospital index (0..5 from HOSPITALS list)
    ("Dr. Khalid Bishara",       "DOCTOR",   0),
    ("Dr. Maya Al-Faisal",       "DOCTOR",   0),
    ("Dr. Faris Mansour",        "DOCTOR",   1),
    ("Dr. Sara Hijazi",          "DOCTOR",   1),
    ("Dr. Tariq Al-Qudah",       "DOCTOR",   2),
    ("Dr. Hala Khasawneh",       "DOCTOR",   2),
    ("Dr. Yousef Al-Majali",     "DOCTOR",   3),
    ("Dr. Lina Touqan",          "DOCTOR",   4),
    ("Dr. Marwan Al-Hourani",    "DOCTOR",   4),
    ("Dr. Nadia Al-Zoubi",       "DOCTOR",   5),
    ("Dr. Walid Sabbagh",        "DOCTOR",   1),
    ("Dr. Reem Barakat",         "DOCTOR",   2),

    ("Tech Hassan Younes",       "LAB_TECH", 0),
    ("Tech Dana Sayegh",         "LAB_TECH", 1),
    ("Tech Bashar Habash",       "LAB_TECH", 1),
    ("Tech Nour Khoury",         "LAB_TECH", 2),
    ("Tech Karim Daher",         "LAB_TECH", 2),
    ("Tech Iman Abu-Ghosh",      "LAB_TECH", 3),
    ("Tech Ziad Halaby",         "LAB_TECH", 4),
    ("Tech Lubna Nashashibi",    "LAB_TECH", 4),
    ("Tech Adel Dabbas",         "LAB_TECH", 5),
    ("Tech Ibrahim Hammad",      "LAB_TECH", 0),

    ("Coord. Heba Al-Bashir",    "MOH",      None),
    ("Coord. Munir Al-Awwad",    "MOH",      None),
    ("Coord. Razan Al-Saadi",    "MOH",      None),
    ("Coord. Saif Al-Tamimi",    "MOH",      None),
]

DEMO_PASSWORD = "JumpDemo!2026"

PATIENT_FIRST = [
    "Yousef","Layla","Omar","Hala","Khaled","Nour","Aya","Mohammad","Salma","Faris",
    "Sara","Tariq","Lina","Khalil","Nadia","Bashar","Maya","Walid","Rana","Hassan",
    "Mariam","Dana","Karim","Lara","Issa","Hadi","Reem","Samir","Yara","Anas",
    "Lubna","Adel","Heba","Ziad","Noor","Marwan","Diana","Rami","Farah","Ibrahim",
    "Razan","Jamal","Hanin","Saeed","Tala","Munir","Iman","Basel","Maha","Saif",
]
PATIENT_LAST = [
    "Al-Khatib","Mansour","Saleh","Tarawneh","Haddad","Nasser","Khoury","Odeh","Awad","Al-Nasr",
    "Sabbagh","Hijazi","Qasem","Sweis","Masarweh","Bishara","Al-Faisal","Habash","Tahboub","Atiyeh",
    "Younes","Sayegh","Daher","Hammad","Al-Qudah","Ammari","Zaghloul","Barakat","Shami","Khasawneh",
    "Abu-Ghosh","Nashashibi","Dabbas","Halaby","Touqan","Al-Majali","Rifai","Al-Hourani","Khaffaf","Al-Zoubi",
    "Hamad","Al-Bakri","Sharif","Al-Saadi","Mahmoud","Al-Awwad","Khalifeh","Al-Bashir","Al-Tamimi","Hijazin",
]
ARABIC_NAMES = [
    "يوسف الخطيب","ليلى منصور","عمر صالح","هلى طروانة","خالد حداد","نور ناصر","آية خوري","محمد عودة","سلمى عواد","فارس النصر",
    "سارة الصباغ","طارق حجازي","لينا قاسم","خليل سويس","نادية مصاروة","بشار بشارة","مايا الفيصل","وليد حباش","رنا تهبوب","حسن عطية",
    "مريم يونس","دانا صايغ","كريم ضاهر","لارا حماد","عيسى القضاة","هادي العماري","ريم زغلول","سمير بركات","يارا الشامي","أنس الخصاونة",
    "لبنى أبو غوش","عادل النشاشيبي","هبة دباس","زياد حلبي","نور توقان","مروان المجالي","ديانا الرفاعي","رامي الحوراني","فرح الخفاف","إبراهيم الزعبي",
    "رزان حمد","جمال البكري","حنين شريف","سعيد السعدي","تالا محمود","منير العواد","إيمان خليفة","باسل البشير","مها التميمي","سيف هجازين",
]

BLOOD_TYPES = ["O+","A+","B+","AB+","O-","A-","B-","AB-"]
ORGANS = ["heart","liver","kidney","lungs","pancreas","cornea"]
URGENCIES = ["routine","urgent","critical"]


def gj_polygon(lat, lng, size=0.25):
    """Tiny placeholder GeoJSON polygon centred on (lat,lng)."""
    return {
        "type": "Feature",
        "geometry": {
            "type": "Polygon",
            "coordinates": [[
                [lng - size, lat - size],
                [lng + size, lat - size],
                [lng + size, lat + size],
                [lng - size, lat + size],
                [lng - size, lat - size],
            ]],
        },
        "properties": {},
    }


class Command(BaseCommand):
    help = "Seed the JUMP database with realistic mock data."

    @transaction.atomic
    def handle(self, *args, **opts):
        self.stdout.write("Wiping existing seed data...")
        # Wipe in dependency order
        TransplantReadinessScore.objects.all().delete()
        FamilyConsentPackage.objects.all().delete()
        Match.objects.all().delete()
        WaitingListEntry.objects.all().delete()
        Donor.objects.all().delete()
        OrganViabilityAssessment.objects.all().delete()
        DonorRegistration.objects.all().delete()
        PortalFAQ.objects.all().delete()
        OutbreakAlert.objects.all().delete()
        WaitingListMortality.objects.all().delete()
        OrganUtilizationStat.objects.all().delete()
        HospitalReadinessSnapshot.objects.all().delete()
        Governorate.objects.all().delete()
        MedicalHistoryEntry.objects.all().delete()
        Patient.objects.all().delete()
        User.objects.exclude(is_superuser=True).delete()
        Hospital.objects.all().delete()

        random.seed(2026)

        self.stdout.write("Creating governorates...")
        govs = {}
        for en, ar, lat, lng in GOVERNORATES:
            g = Governorate.objects.create(
                name_en=en, name_ar=ar,
                centroid_lat=lat, centroid_lng=lng,
                geojson=gj_polygon(lat, lng),
            )
            govs[en] = g

        self.stdout.write("Creating hospitals...")
        hospitals = []
        for name_en, name_ar, gov, auth, lat, lng in HOSPITALS:
            h = Hospital.objects.create(
                name_en=name_en, name_ar=name_ar, governorate=gov,
                is_transplant_authorized=auth, lat=lat, lng=lng,
            )
            hospitals.append(h)

        self.stdout.write("Creating demo users...")
        for email, name, role, hosp_idx in DEMO_USERS:
            u = User(
                email=email, full_name=name, role=role,
                hospital=hospitals[hosp_idx] if hosp_idx is not None else None,
            )
            u.set_password(DEMO_PASSWORD)
            u.save()

        self.stdout.write("Creating extra staff so the network looks realistic...")
        for name, role, hosp_idx in EXTRA_STAFF:
            # Build a plausible work email from the person's name. Strip the
            # "Dr."/"Tech"/"Coord." prefix so the email reads like a real one.
            local = (
                name.split(" ", 1)[1]
                .lower()
                .replace(".", "")
                .replace(" ", ".")
                .replace("'", "")
            )
            u = User(
                email=f"{local}@jump.jo",
                full_name=name,
                role=role,
                hospital=hospitals[hosp_idx] if hosp_idx is not None else None,
            )
            u.set_password(DEMO_PASSWORD)
            u.save()

        doctor = User.objects.get(email="doctor@jump.jo")

        self.stdout.write("Creating patients...")
        patients = []
        # 50 simulated patients spread across all governorates and blood types,
        # with realistic name variety for demos.
        for i in range(50):
            first = PATIENT_FIRST[i % len(PATIENT_FIRST)]
            last = PATIENT_LAST[(i * 7) % len(PATIENT_LAST)]
            ar = ARABIC_NAMES[i % len(ARABIC_NAMES)]
            p = Patient.objects.create(
                national_id=f"98700{1000+i:05d}",
                full_name_en=f"{first} {last}",
                full_name_ar=ar,
                dob=date(1960 + (i % 40), 1 + (i % 12), 1 + (i % 28)),
                blood_type=BLOOD_TYPES[i % len(BLOOD_TYPES)],
                sex="M" if i % 2 == 0 else "F",
                governorate=GOVERNORATES[i % len(GOVERNORATES)][0],
                registered_by=doctor,
            )
            patients.append(p)
            # 2-3 history entries each
            for k in range(2 + (i % 2)):
                MedicalHistoryEntry.objects.create(
                    patient=p,
                    kind=random.choice(["diagnosis","medication","lab_result","radiology","surgery"]),
                    title=random.choice([
                        "Hypertension stage 2","Type II diabetes","Chronic kidney disease",
                        "Hepatitis B carrier","Prior coronary stent","Asthma","Liver cirrhosis Child-Pugh A",
                    ]),
                    body="Routine follow-up. Labs within reference range. No acute concerns.",
                    recorded_at=timezone.now() - timedelta(days=30 * (k + 1)),
                    recorded_by=doctor,
                )

        self.stdout.write("Building waiting list...")
        waiting_entries = []
        # 8 patients on the waiting list
        for i, p in enumerate(patients[:8]):
            w = WaitingListEntry.objects.create(
                recipient_patient=p,
                organ_needed=ORGANS[i % len(ORGANS)],
                urgency=URGENCIES[i % len(URGENCIES)],
                hla_profile={"A": ["02","11"], "B": ["07","27"], "DR": ["15","04"]},
                hospital=hospitals[i % len(hospitals)],
            )
            waiting_entries.append(w)

        self.stdout.write("Registering donors...")
        donors = []
        # 4 donors per brief: 2 deceased, 1 living, 1 pre-registered
        d1 = Donor.objects.create(
            kind="deceased", status="consented",
            patient=patients[10],
            organs_pledged=["heart","liver","kidney","cornea"],
            registering_hospital=hospitals[0],
            attending_user=doctor,
            notes="Brain death confirmed. Family consent pending coordinator visit.",
        )
        d2 = Donor.objects.create(
            kind="deceased", status="pending",
            patient=patients[11],
            organs_pledged=["kidney","cornea"],
            registering_hospital=hospitals[2],
            attending_user=doctor,
            notes="ICU; awaiting second brain-death exam.",
        )
        d3 = Donor.objects.create(
            kind="living", status="consented",
            patient=patients[12],
            organs_pledged=["kidney"],
            registering_hospital=hospitals[1],
            attending_user=doctor,
            notes="Living related donor; sibling match.",
        )
        d4 = Donor.objects.create(
            kind="pre_registered", status="consented",
            organs_pledged=["heart","liver","kidney","lungs","pancreas","cornea"],
            notes="Pre-registered via public donor portal.",
        )
        donors = [d1, d2, d3, d4]

        self.stdout.write("Generating viability assessments for d1...")
        viabilities = [
            ("heart","suitable","EF 58%, no inotropes >24h.", 0.92),
            ("liver","caution","Mild grade-1 steatosis.", 0.78),
            ("kidney","suitable","Creatinine 0.9, normal cortex.", 0.95),
            ("lungs","not_suitable","P/F ratio < 200; aspiration episode.", 0.88),
            ("pancreas","caution","BMI borderline.", 0.71),
            ("cornea","suitable","Donor non-septic.", 0.96),
        ]
        for organ, verdict, rationale, conf in viabilities:
            OrganViabilityAssessment.objects.create(
                patient=d1.patient, organ=organ, verdict=verdict,
                rationale=rationale, confidence=conf,
            )

        self.stdout.write("Creating matches (heart at ~1h 23m for the demo)...")
        # The demo-critical heart match: ~1h 23m remaining of a 4h window (243*60 = 14580s)
        m1 = Match.objects.create(
            donor=d1,
            waiting_list_entry=waiting_entries[0],  # heart
            organ="heart",
            compatibility_score=0.94,
            cold_ischemia_window_seconds=4 * 3600,
            time_remaining_seconds=83 * 60,  # 1h 23m
            status="awaiting_moh",
        )
        TransplantReadinessScore.objects.create(
            match=m1, blood_supply_ok=True, icu_bed_ok=True,
            surgical_team_ok=True, recipient_prepped_ok=False,
        )

        m2 = Match.objects.create(
            donor=d1, waiting_list_entry=waiting_entries[2],
            organ="kidney", compatibility_score=0.88,
            cold_ischemia_window_seconds=24 * 3600,
            time_remaining_seconds=18 * 3600,
            status="awaiting_family",
        )
        m3 = Match.objects.create(
            donor=d3, waiting_list_entry=waiting_entries[1],
            organ="kidney", compatibility_score=0.96,
            cold_ischemia_window_seconds=24 * 3600,
            time_remaining_seconds=22 * 3600,
            status="approved",
        )
        m4 = Match.objects.create(
            donor=d2, waiting_list_entry=waiting_entries[3],
            organ="cornea", compatibility_score=0.81,
            cold_ischemia_window_seconds=7 * 24 * 3600,
            time_remaining_seconds=4 * 24 * 3600,
            status="proposed",
        )
        m5 = Match.objects.create(
            donor=d4, waiting_list_entry=waiting_entries[4],
            organ="liver", compatibility_score=0.72,
            cold_ischemia_window_seconds=12 * 3600,
            time_remaining_seconds=6 * 3600,
            status="connected",
        )

        self.stdout.write("Creating family consent package for d1...")
        FamilyConsentPackage.objects.create(
            donor=d1,
            package_text="Family Conversation Support Package — see template renderer.",
            fatwa_refs=[
                {"authority": "Jordanian Iftaa Department", "ruling": "permitted",
                 "note": "Organ donation ruled permissible as sadaqa jariya when it preserves life."},
            ],
        )

        self.stdout.write("Creating hospital readiness snapshots...")
        for h in hospitals:
            HospitalReadinessSnapshot.objects.create(
                hospital=h,
                icu_beds_available=random.randint(0, 8),
                surgical_team_available=random.choice([True, True, True, False]),
                blood_supply={
                    "O+": random.randint(2, 18),
                    "O-": random.randint(0, 6),
                    "A+": random.randint(2, 14),
                    "A-": random.randint(0, 4),
                    "B+": random.randint(2, 12),
                    "B-": random.randint(0, 3),
                    "AB+": random.randint(0, 3),
                    "AB-": random.randint(0, 2),
                },
            )

        self.stdout.write("Creating six months of utilization & mortality stats...")
        today = date.today()
        for i in range(6):
            year = today.year
            month = today.month - i
            while month <= 0:
                month += 12
                year -= 1
            period = f"{year:04d}-{month:02d}"
            OrganUtilizationStat.objects.create(
                period_month=period,
                expired_count=random.randint(2, 6),
                family_refused_count=random.randint(3, 9),
                unsuitable_count=random.randint(1, 5),
                no_match_count=random.randint(0, 3),
            )
            for organ in ORGANS:
                WaitingListMortality.objects.create(
                    period_month=period, organ=organ,
                    deaths_count=random.randint(0, 6),
                    avg_wait_days=random.randint(120, 720),
                )

        # Make latest month sum to ~23 deaths so the public portal stat lands
        latest_period = today.replace(day=1).strftime("%Y-%m")
        deaths_left = 23
        per = WaitingListMortality.objects.filter(period_month=latest_period).order_by("organ")
        for i, row in enumerate(per):
            v = deaths_left // (len(per) - i) if (len(per) - i) > 0 else 0
            row.deaths_count = v
            row.save()
            deaths_left -= v

        self.stdout.write("Creating active outbreak alert (Hepatitis A — Irbid)...")
        OutbreakAlert.objects.create(
            governorate=govs["Irbid"],
            disease="Hepatitis A",
            severity="moderate",
            started_at=timezone.now() - timedelta(days=12),
            transplant_relevance_note="Donor screening required for IgM anti-HAV in Irbid catchment until outbreak ends.",
        )

        self.stdout.write("Creating Portal FAQ entries...")
        faqs = [
            ("religious",
             "Is organ donation permitted in Islam?",
             "هل التبرع بالأعضاء جائز في الإسلام؟",
             "Yes. The Jordanian Iftaa Department has ruled that organ donation is permissible as a form of charity (sadaqa jariya) when it preserves a human life — provided the donor's dignity is protected and consent is given.",
             "نعم. أصدرت دائرة الإفتاء العام الأردنية فتوى تبيح التبرع بالأعضاء باعتباره صدقة جارية إذا كان الغرض منه إنقاذ حياة إنسان، مع الحفاظ على كرامة المتبرع وأخذ موافقته."),
            ("religious",
             "Will I be buried whole?",
             "هل سيُدفن جسدي كاملاً؟",
             "Yes. Surgical retrieval is performed with full surgical reconstruction; the body's appearance at funeral rites is preserved.",
             "نعم. يُجرى الاستخراج بكل احترام مع إعادة بناء جراحي كامل يحفظ مظهر الجسد."),
            ("religious",
             "Does my family have to agree?",
             "هل يجب موافقة العائلة؟",
             "Even if you have pre-registered, Jordanian law currently requires family consent at the moment of donation. We strongly encourage you to notify your family at registration time.",
             "حتى مع التسجيل المسبق، يتطلب القانون الأردني موافقة العائلة عند التبرع. نوصي بإبلاغ عائلتك عند التسجيل."),
            ("medical",
             "Which organs can I donate?",
             "ما الأعضاء التي يمكنني التبرع بها؟",
             "Heart, lungs, liver, kidneys, pancreas, and corneas. You may pledge any subset.",
             "القلب والرئتان والكبد والكليتان والبنكرياس والقرنية."),
            ("medical",
             "Are there age limits?",
             "هل هناك قيود على العمر؟",
             "There is no upper age limit for registration. Suitability is determined at the time of donation based on the medical assessment.",
             "لا يوجد حد أقصى للعمر للتسجيل؛ يحدد التقييم الطبي عند التبرع مدى الملاءمة."),
            ("medical",
             "Can my illness disqualify me?",
             "هل يمكن للمرض أن يستبعدني؟",
             "Active malignancy or untreated HIV currently disqualify deceased donation. Most other conditions are evaluated case-by-case.",
             "السرطان النشط أو فيروس نقص المناعة غير المعالج يستبعدان حالياً. تُقيَّم الحالات الأخرى بشكل فردي."),
            ("legal",
             "Is my pledge legally binding?",
             "هل تعهدي ملزم قانونياً؟",
             "It is binding intent. Final consent is given by next-of-kin under current Jordanian organ donation law.",
             "هو إعلان نية ملزم؛ الموافقة النهائية يقدمها أقرب الأقارب وفق القانون الأردني."),
            ("legal",
             "How is my data protected?",
             "كيف تُحمى بياناتي؟",
             "All registrations are encrypted at rest and access is restricted to authorised MoH coordinators only. No commercial use, ever.",
             "تُشفّر جميع التسجيلات ولا يصل إليها إلا منسقو وزارة الصحة المخوّلون."),
            ("legal",
             "Can I withdraw my pledge?",
             "هل يمكنني سحب تعهدي؟",
             "Yes, at any time. Contact MoH coordination on the number printed on your donor card.",
             "نعم، في أي وقت. اتصل بمنسق وزارة الصحة على الرقم المطبوع على بطاقتك."),
            ("process",
             "How long does registration take?",
             "كم يستغرق التسجيل؟",
             "Three minutes. National ID, organs pledged, digital signature, family notification — done.",
             "ثلاث دقائق: الرقم الوطني، الأعضاء، التوقيع الرقمي، إشعار العائلة."),
            ("process",
             "What is the QR card for?",
             "ما الغرض من بطاقة QR؟",
             "Medical staff scan it to surface your wishes immediately, removing minutes of decision-making at a critical time.",
             "يقوم الطاقم الطبي بمسحها فوراً لاستعراض رغباتك، مما يوفر دقائق ثمينة في وقت حرج."),
            ("process",
             "Will my family be told if I am ever a donor?",
             "هل ستُبلَّغ عائلتي إذا أصبحتُ متبرعاً؟",
             "Yes. A trained MoH coordinator personally accompanies the family throughout the process.",
             "نعم. يرافق منسق مدرّب من وزارة الصحة العائلة شخصياً طوال الإجراءات."),
        ]
        for cat, q_en, q_ar, a_en, a_ar in faqs:
            PortalFAQ.objects.create(
                category=cat,
                question_en=q_en, question_ar=q_ar,
                answer_en=a_en, answer_ar=a_ar,
            )

        self.stdout.write("Creating 30 sample public portal donor registrations...")
        for i in range(30):
            DonorRegistration.objects.create(
                national_id=f"98800{2000+i:05d}",
                full_name=f"{PATIENT_FIRST[i % len(PATIENT_FIRST)]} {PATIENT_LAST[(i+3) % len(PATIENT_LAST)]}",
                email=f"donor{i}@example.jo",
                dob=date(1980 + (i % 30), 1 + (i % 12), 1 + (i % 28)),
                organs_pledged=random.sample(ORGANS, k=random.randint(2, 6)),
                family_notified=bool(i % 3),
                family_email=f"family{i}@example.jo" if i % 3 else "",
            )

        self.stdout.write(self.style.SUCCESS("Seed complete."))
        self.stdout.write(self.style.SUCCESS(
            f"Demo users (password '{DEMO_PASSWORD}'):"
            f"\n  doctor@jump.jo    (Doctor — King Hussein Medical Center)"
            f"\n  lab@jump.jo       (Lab Tech — King Hussein Medical Center)"
            f"\n  moh@jump.jo       (Ministry of Health Coordinator)"
        ))

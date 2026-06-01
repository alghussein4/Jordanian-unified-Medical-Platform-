"""Management command: seed_all

DESTRUCTIVE, comprehensive demo seeder for the JUMP platform.

This command **deletes ALL existing patient and donor records** (and their
matches / waiting-list entries / surveillance stats) and re-seeds a fresh,
UNOS-granular synthetic dataset:

  * ensures hospitals exist — the 12 verified transplant hospitals plus one
    public hospital per Jordanian governorate (geographic spread);
  * ensures hospital staff + MoH coordinators exist (so FKs resolve);
  * 65 patients + 65 donors per hospital, with realistic Jordanian names and
    full UNOS-style clinical detail (HLA typing, serology, MELD/GFR, PRA,
    medications, allergies, viability scores, cold-ischemia, consent, …);
  * waiting-list entries for a clinically appropriate subset;
  * realistic outbreak distribution (Amman HBV / Zarqa TB / Mafraq Measles);
  * surveillance stats (utilization, mortality, hospital readiness) so the
    MoH insights/forecasting panel has data to reason over.

Scope is KIDNEY + LIVER only — organ enums never include other organs.

Usage:
    python manage.py seed_all
    python manage.py seed_all --per-hospital 65

Users (staff / MoH / superusers) are NEVER deleted.
"""

import random
from datetime import date, timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Hospital, User
from apps.patients.models import MedicalHistoryEntry, Patient, TransplantProfile
from apps.coordination.models import Donor, Match, WaitingListEntry
from apps.surveillance.models import (
    Governorate,
    HospitalReadinessSnapshot,
    OutbreakAlert,
    OrganUtilizationStat,
    WaitingListMortality,
)
from apps.patients.management.commands.seed_patients import (
    MALE_FIRST,
    FEMALE_FIRST,
    SURNAMES,
    KIDNEY_DIAGNOSES,
    LIVER_DIAGNOSES,
    OTHER_DIAGNOSES,
    rand_lab_result,
)

DEMO_PASSWORD = "JumpDemo!2026"

# National-ID prefix that uniquely identifies seed_all patients.
NID_PREFIX = "99"

BLOOD_TYPES = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
BLOOD_TYPE_WEIGHTS = [34, 6, 10, 2, 4, 1, 38, 7]

STAFF_PLAN = [
    ("DOCTOR", "dr"),
    ("DOCTOR", "dr"),
    ("NURSE", "nurse"),
    ("LAB_TECH", "lab"),
    ("RADIOLOGIST", "rad"),
    ("NEUROLOGIST", "neuro"),
]

# Jordan's 12 governorates — used to guarantee one hospital per governorate.
GOVERNORATES = [
    ("Amman", "العاصمة", 31.95, 35.93),
    ("Irbid", "إربد", 32.55, 35.85),
    ("Zarqa", "الزرقاء", 32.07, 36.09),
    ("Mafraq", "المفرق", 32.34, 36.21),
    ("Balqa", "البلقاء", 32.04, 35.73),
    ("Madaba", "مادبا", 31.72, 35.79),
    ("Karak", "الكرك", 31.18, 35.70),
    ("Tafilah", "الطفيلة", 30.84, 35.60),
    ("Maan", "معان", 30.19, 35.73),
    ("Aqaba", "العقبة", 29.53, 35.01),
    ("Jerash", "جرش", 32.28, 35.90),
    ("Ajloun", "عجلون", 32.33, 35.75),
]

MEDICATIONS = [
    "Tacrolimus 2mg BID", "Mycophenolate 1000mg BID", "Prednisone 5mg daily",
    "Amlodipine 5mg daily", "Furosemide 40mg daily", "Erythropoietin weekly",
    "Calcium carbonate 500mg TID", "Lactulose 30ml TID", "Spironolactone 100mg daily",
    "Propranolol 40mg BID", "Insulin glargine 20u nightly", "Atorvastatin 20mg daily",
]
ALLERGIES = ["Penicillin", "Sulfa drugs", "Iodine contrast", "Aspirin", "NKDA"]
HLA_A = ["A1", "A2", "A3", "A11", "A24", "A26", "A29", "A32", "A68"]
HLA_B = ["B7", "B8", "B27", "B35", "B44", "B51", "B52", "B58", "B62"]
HLA_C = ["Cw3", "Cw4", "Cw6", "Cw7", "Cw12", "Cw15"]
HLA_DR = ["DR1", "DR4", "DR7", "DR11", "DR13", "DR15", "DR17"]
HLA_DQ = ["DQ2", "DQ4", "DQ6", "DQ7", "DQ8"]
COD = ["cva", "tbi", "anoxia", "cns_tumor", "other"]
COD_WEIGHTS = [44, 33, 15, 5, 3]


def _slug(hospital, idx):
    base = "".join(ch for ch in hospital.name_en.lower() if ch.isalnum())[:10]
    return f"{base}{idx}"


def _rand_dob(min_age=18, max_age=80):
    today = date.today()
    return today - timedelta(days=random.randint(min_age * 365, max_age * 365))


def _serology(p_pos=0.04):
    return random.choices(["negative", "positive"], weights=[1 - p_pos, p_pos])[0]


def _hla():
    return {
        "A": random.sample(HLA_A, 2),
        "B": random.sample(HLA_B, 2),
        "C": random.sample(HLA_C, 2),
        "DR": random.sample(HLA_DR, 2),
        "DQ": random.sample(HLA_DQ, 2),
    }


class Command(BaseCommand):
    help = "DESTRUCTIVE: wipe and re-seed UNOS-granular patients + donors."

    def add_arguments(self, parser):
        parser.add_argument(
            "--per-hospital", type=int, default=65,
            help="Patients AND donors per hospital (default 65).",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        random.seed(20260601)
        per = options["per_hospital"]

        self._wipe()
        self.stdout.write("Ensuring verified hospitals exist…")
        call_command("seed_hospitals")
        hospitals = self._ensure_governorate_coverage()
        self._ensure_staff(hospitals)
        self._ensure_moh()

        now = timezone.now()
        total_p = total_d = total_w = 0
        for hi, hospital in enumerate(hospitals):
            staff = list(User.objects.filter(hospital=hospital))
            for seq in range(per):
                p = self._make_patient(hi, seq, hospital, staff, now)
                total_p += 1
                if p.waiting_list_since:
                    total_w += 1
            for seq in range(per):
                self._make_donor(hospital, staff, now)
                total_d += 1
        self.stdout.write(self.style.SUCCESS(
            f"  patients: {total_p}, donors: {total_d}, waiting-list: {total_w}"
        ))

        self._seed_outbreaks(now)
        self._seed_surveillance(hospitals, now)

        self.stdout.write(self.style.SUCCESS(
            f"\n  ✓ seed_all complete — "
            f"{Hospital.objects.count()} hospitals, "
            f"{Patient.objects.count()} patients, {Donor.objects.count()} donors."
        ))

    # ── destructive wipe ────────────────────────────────────────────────────
    def _wipe(self):
        Match.objects.all().delete()
        WaitingListEntry.objects.all().delete()
        Donor.objects.all().delete()
        n = Patient.objects.count()
        Patient.objects.all().delete()  # cascades history, notes, profiles, etc.
        OutbreakAlert.objects.all().delete()
        OrganUtilizationStat.objects.all().delete()
        WaitingListMortality.objects.all().delete()
        HospitalReadinessSnapshot.objects.all().delete()
        self.stdout.write(self.style.WARNING(
            f"  wiped {n} patients + all donors/matches/waiting-list/surveillance."
        ))

    # ── hospitals ─────────────────────────────────────────────────────────────
    def _ensure_governorate_coverage(self):
        existing_govs = set(
            Hospital.objects.values_list("governorate", flat=True)
        )
        for name_en, name_ar, lat, lng in GOVERNORATES:
            if name_en in existing_govs:
                continue
            Hospital.objects.create(
                name_en=f"{name_en} Public Hospital",
                name_ar=f"مستشفى {name_ar} الحكومي",
                governorate=name_en,
                city=name_en,
                sector="public",
                is_transplant_authorized=True,
                organs_authorized=["kidney", "liver"],
                lat=lat, lng=lng,
            )
            self.stdout.write(f"  created governorate hospital: {name_en}")
        return list(Hospital.objects.order_by("id"))

    def _ensure_staff(self, hospitals):
        created = 0
        for hi, hospital in enumerate(hospitals):
            if User.objects.filter(hospital=hospital).exists():
                continue
            for si, (role, prefix) in enumerate(STAFF_PLAN):
                email = f"{prefix}.{_slug(hospital, hi)}.{si}@jump.jo"
                if User.objects.filter(email=email).exists():
                    continue
                u = User(
                    email=email,
                    full_name=f"{random.choice(MALE_FIRST + FEMALE_FIRST)} "
                              f"{random.choice(SURNAMES)}",
                    role=role,
                    hospital=hospital,
                )
                u.set_password(DEMO_PASSWORD)
                u.save()
                created += 1
        self.stdout.write(f"  staff ensured ({created} created).")

    def _ensure_moh(self):
        for i, name in enumerate(["Dr. Faisal Al-Majali", "Dr. Reem Obeidat"]):
            email = f"moh.{i}@jump.jo"
            if not User.objects.filter(email=email).exists():
                u = User(email=email, full_name=name, role="MOH")
                u.set_password(DEMO_PASSWORD)
                u.save()

    # ── patients ──────────────────────────────────────────────────────────────
    def _make_patient(self, hi, seq, hospital, staff, now):
        sex = random.choice(["M", "F"])
        first = random.choice(MALE_FIRST if sex == "M" else FEMALE_FIRST)
        last = random.choice(SURNAMES)
        nid = f"{NID_PREFIX}{hi:02d}{seq:06d}"
        registered_by = random.choice(staff) if staff else None
        urgency = random.choices(["routine", "urgent", "critical"], weights=[70, 22, 8])[0]
        track = random.choice(["kidney", "liver"])
        reg_date = (now - timedelta(days=random.randint(30, 1500))).date()

        p = Patient(
            national_id=nid,
            full_name_en=f"{first} {last}",
            dob=_rand_dob(),
            blood_type=random.choices(BLOOD_TYPES, weights=BLOOD_TYPE_WEIGHTS)[0],
            sex=sex,
            governorate=hospital.governorate or "Amman",
            hospital=hospital,
            registered_by=registered_by,
            urgency=urgency,
            weight_kg=round(random.uniform(48, 110), 1),
            height_cm=round(random.uniform(150, 188), 1),
            current_medications=random.sample(MEDICATIONS, random.randint(2, 5)),
            allergies=[random.choice(ALLERGIES)],
            insurance_number=f"INS-{random.randint(100000, 999999)}",
            referring_physician=f"Dr. {random.choice(SURNAMES)}",
            registration_date=reg_date,
            transplant_history=random.random() < 0.12,
            last_crossmatch_date=(now - timedelta(days=random.randint(5, 200))).date(),
            hla_typing=_hla(),
            cmv_status=_serology(0.45),
            ebv_status=_serology(0.40),
            hepatitis_b_surface_ag=_serology(0.03),
            hepatitis_c_ab=_serology(0.05),
            hiv_ab="negative",
        )
        if p.transplant_history:
            p.transplant_history_date = (now - timedelta(days=random.randint(400, 3500))).date()

        if track == "kidney":
            p.primary_diagnosis = random.choice(KIDNEY_DIAGNOSES)[0]
            p.gfr = round(random.uniform(6, 28), 1)
            p.pra_percentage = round(random.uniform(0, 98), 1)
            p.dialysis_start_date = (now - timedelta(days=random.randint(90, 2200))).date()
            p.egfr_trend = self._trend(now, base=p.gfr, drift=-1.2)
        else:
            p.primary_diagnosis = random.choice(LIVER_DIAGNOSES)[0]
            p.meld_score = random.randint(8, 40)
            p.egfr_trend = self._trend(now, base=random.uniform(55, 95), drift=-2.0)
        p.secondary_diagnoses = [random.choice(OTHER_DIAGNOSES)[0]]

        # ~28% are actively waitlisted.
        if random.random() < 0.28:
            p.unos_status = random.choices(["1A", "1B", "2", "7"], weights=[8, 18, 60, 14])[0]
            p.waiting_list_since = (now - timedelta(days=random.randint(20, 1800))).date()
        p.save()

        for _ in range(random.randint(1, 3)):
            roll = random.random()
            if roll < 0.5:
                title, body = random.choice(
                    KIDNEY_DIAGNOSES if track == "kidney" else LIVER_DIAGNOSES)
                kind = "diagnosis"
            elif roll < 0.8:
                title, body = rand_lab_result()
                kind = "lab_result"
            else:
                title, body = random.choice(OTHER_DIAGNOSES)
                kind = "diagnosis"
            MedicalHistoryEntry.objects.create(
                patient=p, kind=kind, title=title, body=body,
                recorded_at=now - timedelta(days=random.randint(1, 900)),
                recorded_by=registered_by,
            )

        if p.waiting_list_since:
            self._add_waiting_entry(p, hospital, track, now)
        return p

    def _trend(self, now, base, drift):
        out = []
        val = max(base - drift * 5, 5)
        for i in range(6):
            month = (now - timedelta(days=(5 - i) * 30)).strftime("%Y-%m")
            val = max(val + drift + random.uniform(-1, 1), 4)
            out.append({"month": month, "value": round(val, 1)})
        return out

    def _add_waiting_entry(self, p, hospital, track, now):
        entry = WaitingListEntry(
            recipient_patient=p, organ_needed=track, urgency=p.urgency,
            hospital=hospital, hla_profile=p.hla_typing,
            height_cm=p.height_cm, weight_kg=p.weight_kg,
        )
        if track == "kidney":
            entry.cpra = p.pra_percentage or 0
            entry.dialysis_start_date = p.dialysis_start_date
            entry.diabetes = random.random() < 0.35
            entry.prior_solid_organ_transplant = p.transplant_history
            entry.on_dialysis = True
        else:
            entry.lab_bilirubin = round(random.uniform(0.6, 18), 1)
            entry.lab_inr = round(random.uniform(0.9, 3.2), 1)
            entry.lab_creatinine = round(random.uniform(0.6, 3.5), 1)
            entry.lab_sodium = round(random.uniform(125, 142), 1)
            entry.lab_albumin = round(random.uniform(2.0, 4.5), 1)
            entry.liver_status_1a = p.unos_status == "1A"
            entry.labs_updated_at = now - timedelta(days=random.randint(1, 30))
        entry.save()

    # ── donors ──────────────────────────────────────────────────────────────
    def _make_donor(self, hospital, staff, now):
        sex = random.choice(["M", "F"])
        first = random.choice(MALE_FIRST if sex == "M" else FEMALE_FIRST)
        last = random.choice(SURNAMES)
        kind = random.choices(
            ["deceased_brain", "deceased_cardiac", "living"], weights=[64, 16, 20])[0]
        deceased = kind.startswith("deceased")
        organs = random.choice([["kidney"], ["liver"], ["kidney", "liver"]])
        bld = random.choices(BLOOD_TYPES, weights=BLOOD_TYPE_WEIGHTS)[0]
        bd_at = now - timedelta(hours=random.randint(2, 36)) if deceased else None

        d = Donor(
            kind=kind,
            status=random.choices(["pending", "consented", "unavailable"], weights=[30, 60, 10])[0],
            organs_pledged=organs,
            registering_hospital=hospital,
            procurement_hospital=hospital,
            attending_user=random.choice(staff) if staff else None,
            full_name=f"{first} {last}",
            national_id=f"{NID_PREFIX}D{random.randint(1000000, 9999999)}",
            dob=_rand_dob(18, 70),
            sex=sex,
            blood_type=bld,
            nationality="Jordanian",
            donor_age=random.randint(18, 70),
            donor_height_cm=round(random.uniform(150, 190), 1),
            donor_weight_kg=round(random.uniform(50, 105), 1),
            donor_hypertension=random.random() < 0.25,
            donor_diabetes=random.random() < 0.18,
            donor_serum_creatinine=round(random.uniform(0.6, 2.4), 2),
            donor_hcv_positive=random.random() < 0.05,
            donor_hla_profile=_hla(),
            donor_cmv_status=_serology(0.45),
            donor_ebv_status=_serology(0.40),
            donor_hbsag=_serology(0.03),
            donor_hiv_ab="negative",
            organ_viability_scores={o: random.randint(55, 96) for o in organs},
            extraction_team_lead=f"Dr. {random.choice(SURNAMES)}" if deceased else "",
            family_contact_name=f"{random.choice(MALE_FIRST)} {last}",
            family_contact_phone=f"+9627{random.randint(70000000, 99999999)}",
        )
        if deceased:
            cod = random.choices(COD, weights=COD_WEIGHTS)[0]
            d.cause_of_death = cod
            d.donor_cod_cva = cod == "cva"
            d.brain_death_declared_at = bd_at
            d.cold_ischemia_start = bd_at + timedelta(hours=random.randint(1, 4))
            d.consent_type = random.choices(
                ["registry", "family", "donor_card"], weights=[30, 55, 15])[0]
        else:
            d.consent_type = "registry"
        d.save()
        return d

    # ── outbreaks (Issue 15) ─────────────────────────────────────────────────
    def _seed_outbreaks(self, now):
        def gov(name_en, name_ar, lat, lng):
            g, _ = Governorate.objects.get_or_create(
                name_en=name_en,
                defaults={"name_ar": name_ar, "centroid_lat": lat, "centroid_lng": lng},
            )
            return g

        OutbreakAlert.objects.create(
            governorate=gov("Amman", "العاصمة", 31.95, 35.93),
            disease="Hepatitis B", severity="moderate", started_at=now - timedelta(days=20),
            transplant_relevance_note=(
                "HBsAg screening mandatory for all procurement teams operating "
                "in Amman facilities."),
        )
        OutbreakAlert.objects.create(
            governorate=gov("Zarqa", "الزرقاء", 32.07, 36.09),
            disease="Tuberculosis (TB)", severity="high", started_at=now - timedelta(days=14),
            transplant_relevance_note=(
                "Active TB outbreak. Defer lung procurement from Zarqa hospitals. "
                "All recipients require TB screening before transplantation."),
        )
        OutbreakAlert.objects.create(
            governorate=gov("Mafraq", "المفرق", 32.34, 36.21),
            disease="Measles", severity="low", started_at=now - timedelta(days=8),
            transplant_relevance_note=(
                "Pediatric measles cluster. Standard MMR immunity verification "
                "required for transplant teams."),
        )
        self.stdout.write("  outbreaks: 3 (Amman HBV / Zarqa TB / Mafraq Measles).")

    # ── surveillance stats (for MoH insights, Issue 10) ──────────────────────
    def _seed_surveillance(self, hospitals, now):
        for i in range(6):
            month = (now - timedelta(days=(5 - i) * 30)).strftime("%Y-%m")
            OrganUtilizationStat.objects.update_or_create(
                period_month=month,
                defaults={
                    "expired_count": random.randint(1, 6),
                    "family_refused_count": random.randint(2, 9),
                    "unsuitable_count": random.randint(1, 5),
                    "no_match_count": random.randint(0, 4),
                },
            )
            for organ in ["kidney", "liver"]:
                WaitingListMortality.objects.create(
                    period_month=month, organ=organ,
                    deaths_count=random.randint(0, 5),
                    avg_wait_days=random.randint(180, 900),
                )
        for hospital in hospitals:
            HospitalReadinessSnapshot.objects.create(
                hospital=hospital,
                icu_beds_available=random.randint(0, 12),
                surgical_team_available=random.random() < 0.7,
                blood_supply={bt: random.randint(0, 30) for bt in BLOOD_TYPES},
            )
        self.stdout.write("  surveillance stats seeded (utilization/mortality/readiness).")

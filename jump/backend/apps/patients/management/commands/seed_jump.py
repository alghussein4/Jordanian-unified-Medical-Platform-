"""
Management command: seed_jump

Final-demo dataset for the JUMP platform. Idempotent and self-contained:

  * ensures the 12 verified transplant hospitals exist (delegates to
    ``seed_hospitals``);
  * creates 72 hospital staff (6 per hospital) plus 2 MoH coordinators;
  * creates 780 patients (65 per hospital) with realistic Jordanian names and
    medical history — Jordan University Hospital gets a richer history;
  * attaches waiting-list entries and transplant profiles (post-Tx graft
    monitoring) for demo flows.

Scope is KIDNEY + LIVER only.

Usage:
    python manage.py seed_jump            # full dataset
    python manage.py seed_jump --clear    # wipe seed_jump rows first

Deterministic national IDs (prefix ``95``) make re-runs skip existing rows,
so the command is safe to run repeatedly. It does NOT touch the patients
created by seed_demo / seed_patients (those use other ID prefixes).
"""

import random
from datetime import date, timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Hospital, User
from apps.patients.models import (
    MedicalHistoryEntry,
    Patient,
    TransplantProfile,
)
from apps.coordination.models import WaitingListEntry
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

# National-ID prefix that uniquely identifies seed_jump patients.
NID_PREFIX = "95"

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

IMMUNO_KIDNEY = ["Tacrolimus", "Mycophenolate", "Prednisone"]
IMMUNO_LIVER = ["Tacrolimus", "Mycophenolate", "Prednisone"]


def _slug(hospital: Hospital, idx: int) -> str:
    base = "".join(ch for ch in hospital.name_en.lower() if ch.isalnum())[:10]
    return f"{base}{idx}"


def _rand_dob(min_age=18, max_age=80):
    today = date.today()
    return today - timedelta(days=random.randint(min_age * 365, max_age * 365))


class Command(BaseCommand):
    help = "Seed the JUMP final-demo dataset (12 hospitals, 74 staff, 780 patients)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--clear", action="store_true",
            help="Delete previously seeded seed_jump rows before re-seeding.",
        )
        parser.add_argument(
            "--per-hospital", type=int, default=65,
            help="Patients per hospital (default 65 → 780 total).",
        )

    def handle(self, *args, **options):
        random.seed(20260531)  # deterministic dataset

        if options["clear"]:
            self._clear()

        self.stdout.write("Ensuring 12 verified hospitals exist…")
        call_command("seed_hospitals")

        hospitals = list(Hospital.objects.order_by("id"))
        if not hospitals:
            self.stderr.write("No hospitals found after seed_hospitals — aborting.")
            return

        self._seed_staff(hospitals)
        self._seed_moh()
        self._seed_patients(hospitals, options["per_hospital"])

        self.stdout.write(self.style.SUCCESS(
            f"\n  ✓ seed_jump complete: {Hospital.objects.count()} hospitals, "
            f"{User.objects.count()} users, "
            f"{Patient.objects.filter(national_id__startswith=NID_PREFIX).count()} demo patients, "
            f"{TransplantProfile.objects.count()} transplant profiles, "
            f"{WaitingListEntry.objects.count()} waiting-list entries."
        ))

    # ── clear ─────────────────────────────────────────────────────────────
    def _clear(self):
        pats = Patient.objects.filter(national_id__startswith=NID_PREFIX)
        n = pats.count()
        pats.delete()
        staff = User.objects.filter(email__endswith="@jump.jo").exclude(role="PATIENT")
        s = staff.count()
        staff.delete()
        self.stdout.write(self.style.WARNING(
            f"Cleared {n} demo patients and {s} demo staff."
        ))

    # ── staff ─────────────────────────────────────────────────────────────
    def _seed_staff(self, hospitals):
        created = 0
        for hi, hospital in enumerate(hospitals):
            for si, (role, prefix) in enumerate(STAFF_PLAN):
                first = random.choice(MALE_FIRST + FEMALE_FIRST)
                last = random.choice(SURNAMES)
                email = f"{prefix}.{_slug(hospital, hi)}.{si}@jump.jo"
                if User.objects.filter(email=email).exists():
                    continue
                u = User(
                    email=email,
                    full_name=f"{first} {last}",
                    role=role,
                    hospital=hospital,
                )
                u.set_password(DEMO_PASSWORD)
                u.save()
                created += 1
        self.stdout.write(f"  staff: {created} created (skipped existing).")

    def _seed_moh(self):
        for i, name in enumerate(["Dr. Faisal Al-Majali", "Dr. Reem Obeidat"]):
            email = f"moh.{i}@jump.jo"
            if User.objects.filter(email=email).exists():
                continue
            u = User(email=email, full_name=name, role="MOH")
            u.set_password(DEMO_PASSWORD)
            u.save()
        self.stdout.write("  MoH coordinators ensured.")

    # ── patients ──────────────────────────────────────────────────────────
    def _seed_patients(self, hospitals, per_hospital):
        created = 0
        now = timezone.now()
        juh_id = next(
            (h.id for h in hospitals if "Jordan University Hospital" in h.name_en),
            None,
        )
        for hi, hospital in enumerate(hospitals):
            rich = hospital.id == juh_id
            staff = list(User.objects.filter(hospital=hospital))
            for seq in range(per_hospital):
                nid = f"{NID_PREFIX}{hi:02d}{seq:06d}"
                if Patient.objects.filter(national_id=nid).exists():
                    continue
                with transaction.atomic():
                    p = self._make_patient(nid, hospital, staff, now, rich)
                    created += 1
        self.stdout.write(f"  patients: {created} created (skipped existing).")

    def _make_patient(self, nid, hospital, staff, now, rich):
        sex = random.choice(["M", "F"])
        first = random.choice(MALE_FIRST if sex == "M" else FEMALE_FIRST)
        last = random.choice(SURNAMES)
        registered_by = random.choice(staff) if staff else None
        urgency = random.choices(
            ["routine", "urgent", "critical"], weights=[70, 22, 8]
        )[0]

        p = Patient.objects.create(
            national_id=nid,
            full_name_en=f"{first} {last}",
            dob=_rand_dob(),
            blood_type=random.choices(BLOOD_TYPES, weights=BLOOD_TYPE_WEIGHTS)[0],
            sex=sex,
            governorate=hospital.governorate or "Amman",
            hospital=hospital,
            registered_by=registered_by,
            urgency=urgency,
        )

        # Medical history — richer at JUH.
        n_entries = random.randint(3, 6) if rich else random.randint(1, 2)
        track = random.choice(["kidney", "liver"])
        diag_pool = KIDNEY_DIAGNOSES if track == "kidney" else LIVER_DIAGNOSES
        for _ in range(n_entries):
            roll = random.random()
            if roll < 0.5:
                title, body = random.choice(diag_pool)
                kind = "diagnosis"
            elif roll < 0.8:
                title, body = rand_lab_result()
                kind = "lab_result"
            else:
                title, body = random.choice(OTHER_DIAGNOSES)
                kind = "diagnosis"
            MedicalHistoryEntry.objects.create(
                patient=p,
                kind=kind,
                title=title,
                body=body,
                recorded_at=now - timedelta(days=random.randint(1, 900)),
                recorded_by=registered_by,
            )

        roll = random.random()
        if roll < 0.22:
            self._add_waiting_entry(p, hospital, track, now)
        elif roll < 0.37:
            self._add_transplant_profile(p, track, now)
        return p

    def _add_waiting_entry(self, p, hospital, track, now):
        organ = track
        entry = WaitingListEntry(
            recipient_patient=p,
            organ_needed=organ,
            urgency=p.urgency,
            hospital=hospital,
            height_cm=round(random.uniform(150, 188), 1),
            weight_kg=round(random.uniform(48, 110), 1),
        )
        if organ == "kidney":
            entry.cpra = round(random.uniform(0, 98), 1)
            entry.dialysis_start_date = (now - timedelta(days=random.randint(90, 2200))).date()
            entry.diabetes = random.random() < 0.35
            entry.prior_solid_organ_transplant = random.random() < 0.12
        else:
            entry.lab_bilirubin = round(random.uniform(0.6, 18), 1)
            entry.lab_inr = round(random.uniform(0.9, 3.2), 1)
            entry.lab_creatinine = round(random.uniform(0.6, 3.5), 1)
            entry.lab_sodium = round(random.uniform(125, 142), 1)
            entry.lab_albumin = round(random.uniform(2.0, 4.5), 1)
            entry.liver_status_1a = random.random() < 0.05
            entry.labs_updated_at = now - timedelta(days=random.randint(1, 30))
        entry.save()

    def _add_transplant_profile(self, p, track, now):
        organ = track
        tx_date = (now - timedelta(days=random.randint(60, 2400))).date()
        # ~30% of grafts are "struggling" to show the graft-health engine.
        struggling = random.random() < 0.30
        prof = TransplantProfile(
            patient=p,
            organ=organ,
            transplant_date=tx_date,
            donor_source=random.choices(["deceased", "living"], weights=[65, 35])[0],
            donor_age=random.randint(20, 65),
            hla_mismatches=random.randint(0, 6),
            cold_ischemia_hours=round(random.uniform(2, 26), 1),
            immunosuppression=IMMUNO_KIDNEY if organ == "kidney" else IMMUNO_LIVER,
            tacrolimus_level=round(random.uniform(3.5, 12), 1),
            rejection_episodes=random.choices([0, 1, 2], weights=[75, 20, 5])[0],
            last_labs_at=now - timedelta(days=random.randint(1, 45)),
        )
        if organ == "kidney":
            prof.baseline_creatinine = round(random.uniform(0.9, 1.4), 2)
            if struggling:
                prof.current_creatinine = round(random.uniform(1.8, 3.6), 2)
                prof.current_egfr = round(random.uniform(18, 42), 1)
            else:
                prof.current_creatinine = round(random.uniform(0.9, 1.5), 2)
                prof.current_egfr = round(random.uniform(55, 95), 1)
        else:
            if struggling:
                prof.current_bilirubin = round(random.uniform(2.5, 9), 1)
                prof.current_alt = random.randint(80, 320)
                prof.current_ast = random.randint(70, 300)
                prof.current_albumin = round(random.uniform(2.4, 3.2), 1)
                prof.current_inr = round(random.uniform(1.4, 2.4), 1)
            else:
                prof.current_bilirubin = round(random.uniform(0.4, 1.2), 1)
                prof.current_alt = random.randint(15, 45)
                prof.current_ast = random.randint(12, 40)
                prof.current_albumin = round(random.uniform(3.8, 4.8), 1)
                prof.current_inr = round(random.uniform(0.9, 1.2), 1)
        prof.save()

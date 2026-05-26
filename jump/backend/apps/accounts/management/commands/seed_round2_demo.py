"""Round-2 idempotent demo seed.

Adds the new staff roles, MoH multi-hospital assignment, two living-donor
applications (one in workup, one awaiting MoH decision), one brain-death
confirmation in progress, and a handful of notification log rows so the bell
shows real history. Safe to re-run; existing rows are reused or updated.
"""
from __future__ import annotations

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Hospital, MohHospitalAssignment, User
from apps.coordination.models import (
    BrainDeathConfirmation,
    LivingDonorApplication,
    LivingDonorWorkup,
)
from apps.notifications.models import NotificationLog
from apps.patients.models import ClinicalNote, Patient

DEMO_PASSWORD = "JumpDemo!2026"

# Round 4: ten named staff accounts. KHMC carries the bulk of demo data;
# JUH and the MoH coordinator round out the cross-hospital flows.
KHMC_STAFF = [
    ("ahmad.nabulsi@jump.jo",  "Dr. Ahmad Nabulsi",           "DOCTOR"),
    ("hala.khasawneh@jump.jo", "Dr. Hala Khasawneh",          "RADIOLOGIST"),
    ("layla.mansour@jump.jo",  "Nurse Layla Mansour",         "NURSE"),
    ("khaled.awad@jump.jo",    "Khaled Awad",                 "HOSPITAL_COORDINATOR"),
    ("omar.haddad@jump.jo",    "Dr. Omar Haddad",             "NEUROLOGIST"),
    ("sara.tarawneh@jump.jo",  "Dr. Sara Tarawneh",           "NEUROLOGIST"),
    ("nour.saleh@jump.jo",     "Nour Saleh",                  "LAB_TECH"),
]
JUH_STAFF = [
    ("rami.qasem@jump.jo",     "Dr. Rami Qasem",              "DOCTOR"),
    ("lina.barakat@jump.jo",   "Lina Barakat",                "HOSPITAL_COORDINATOR"),
]
MOH_STAFF = [
    ("coordinator.moh@jump.jo", "MoH Coordinator (Amman)",    "MOH"),
]

# Super lab account: full Lab Tech role + Django superuser powers
# (is_staff=True, is_superuser=True). Useful for the lab team to access
# Django admin and bypass any per-hospital scoping if ever needed.
SUPER_LAB_EMAIL = "superlab@jump.jo"
SUPER_LAB_NAME = "Super Lab Admin"

# Old generic Round-2/3 emails that are now superseded by the named accounts.
LEGACY_EMAILS = [
    "nurse@jump.jo",
    "coordinator@jump.jo",
    "radiologist@jump.jo",
    "neurologist1@jump.jo",
    "neurologist2@jump.jo",
]


def _khmc():
    return (
        Hospital.objects.filter(name_en__icontains="King Hussein Medical Center").first()
        or Hospital.objects.first()
    )


def _juh():
    return Hospital.objects.filter(name_en__icontains="Jordan University Hospital").first()


def _moh_user():
    return User.objects.filter(role="MOH").order_by("id").first()


def _doctor():
    return User.objects.filter(role="DOCTOR").order_by("id").first()


class Command(BaseCommand):
    help = "Seed Round-2 demo data (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--with-notes",
            action="store_true",
            help="Also seed demo clinical notes and patient urgency flags.",
        )

    @transaction.atomic
    # pylint: disable=unused-argument,too-many-branches,too-many-statements
    def handle(self, *args, **opts):
        khmc = _khmc()
        if not khmc:
            # Be friendly: auto-run seed_hospitals so a fresh clone gets
            # everything in one shot, instead of silently bailing.
            from django.core.management import call_command
            self.stdout.write("No hospitals found — running seed_hospitals first…")
            call_command("seed_hospitals")
            khmc = _khmc()
            if not khmc:
                self.stderr.write("seed_hospitals did not create any hospitals; aborting.")
                return

        juh = _juh()

        # ── 0) Sweep legacy Round-2/3 generic emails so we don't double up ─
        deleted = User.objects.filter(email__in=LEGACY_EMAILS).delete()[0]
        if deleted:
            self.stdout.write(f"  legacy users deleted: {deleted}")

        # ── 1) Ten named staff accounts ───────────────────────────────────
        rosters = [(KHMC_STAFF, khmc), (JUH_STAFF, juh), (MOH_STAFF, None)]
        for roster, hospital in rosters:
            if hospital is None and any(role != "MOH" for _, _, role in roster):
                continue
            for email, name, role in roster:
                hosp = None if role == "MOH" else hospital
                user, created = User.objects.get_or_create(
                    email=email,
                    defaults={"full_name": name, "role": role, "hospital": hosp, "is_active": True},
                )
                if not created:
                    user.full_name = name
                    user.role = role
                    user.hospital = hosp
                    user.is_active = True
                user.set_password(DEMO_PASSWORD)
                user.save()
                self.stdout.write(f"  user {'+' if created else '~'} {email} ({role})")

        # ── 1b) Super lab account (Lab Tech + Django superuser) ───────────
        super_lab, created = User.objects.get_or_create(
            email=SUPER_LAB_EMAIL,
            defaults={
                "full_name": SUPER_LAB_NAME,
                "role": "LAB_TECH",
                "hospital": khmc,
                "is_active": True,
                "is_staff": True,
                "is_superuser": True,
            },
        )
        super_lab.full_name = SUPER_LAB_NAME
        super_lab.role = "LAB_TECH"
        super_lab.hospital = khmc
        super_lab.is_active = True
        super_lab.is_staff = True
        super_lab.is_superuser = True
        super_lab.set_password(DEMO_PASSWORD)
        super_lab.save()
        self.stdout.write(
            f"  user {'+' if created else '~'} {SUPER_LAB_EMAIL} (LAB_TECH + superuser)"
        )

        # ── 2) MoH multi-hospital assignment ──────────────────────────────
        moh = (
            User.objects.filter(email="coordinator.moh@jump.jo").first()
            or _moh_user()
        )
        if moh and juh:
            for h, primary in ((khmc, True), (juh, False)):
                obj, created = MohHospitalAssignment.objects.get_or_create(
                    moh_user=moh, hospital=h, defaults={"is_primary": primary},
                )
                if not created and obj.is_primary != primary:
                    obj.is_primary = primary
                    obj.save(update_fields=["is_primary"])
                self.stdout.write(f"  moh-assign {'+' if created else '~'} {moh.email} → {h.name_en[:40]}")
        else:
            self.stdout.write("  moh-assign  skipped (no MoH user or JUH)")

        # ── 3) Two living-donor applications ──────────────────────────────
        doctor = _doctor()
        patients = list(
            Patient.objects.filter(hospital=khmc).order_by("id")[:4]
        ) or list(Patient.objects.order_by("id")[:4])
        if len(patients) >= 2:
            self._seed_living_donor(
                donor=patients[0], recipient=patients[1], doctor=doctor, hospital=khmc,
                kind="directed", relationship="Sibling",
                organs=["kidney"], status="workup_in_progress",
                workup_completed=2, workup_total=4,
            )
            recipient = patients[2] if len(patients) >= 3 else patients[1]
            self._seed_living_donor(
                donor=patients[-1], recipient=recipient, doctor=doctor, hospital=khmc,
                kind="directed", relationship="Spouse",
                organs=["kidney"], status="submitted_to_moh",
                workup_completed=4, workup_total=4,
            )
        else:
            self.stdout.write("  living-donor  skipped (need ≥2 patients)")

        # ── 4) One in-progress brain-death confirmation ───────────────────
        n1 = User.objects.filter(email="omar.haddad@jump.jo").first()
        n2 = User.objects.filter(email="sara.tarawneh@jump.jo").first()
        bd_patient = next((p for p in patients if not hasattr(p, "brain_death")), None)
        if bd_patient:
            _bd, created = BrainDeathConfirmation.objects.get_or_create(
                patient=bd_patient,
                defaults={
                    "gcs_score": 3,
                    "apnea_test_result": "pass",
                    "confirmed_by_neurologist_1": n1 or doctor,
                    "confirmed_at_1": timezone.now() - timedelta(hours=2),
                    "certifying_hospital": khmc,
                },
            )
            self.stdout.write(f"  brain-death {'+' if created else '~'} patient#{bd_patient.id}")
            # Round 3: lock the assessment to the two seeded neurologists.
            if n1 and n2:
                bd_patient.assigned_neurologist_1 = n1
                bd_patient.assigned_neurologist_2 = n2
                bd_patient.brain_death_assessment_locked = True
                bd_patient.save(update_fields=[
                    "assigned_neurologist_1", "assigned_neurologist_2",
                    "brain_death_assessment_locked",
                ])
                self.stdout.write(f"  brain-death  locked to {n1.email} + {n2.email}")
            if bd_patient.donor_status in ("not_donor", ""):
                bd_patient.donor_status = "brain_death_suspected"
                bd_patient.save(update_fields=["donor_status"])
        else:
            self.stdout.write("  brain-death  skipped (no eligible patient)")

        # ── 5) Five sample notifications for the bell ─────────────────────
        if doctor:
            samples = [
                ("lab_result_uploaded",       "Lab result uploaded for Patient #" + str(patients[0].id) if patients else "Lab result uploaded", "Creatinine 1.4 mg/dL — within range."),
                ("imaging_result_uploaded",   "Imaging result uploaded",                "Chest X-ray report attached to patient file."),
                ("cold_ischemia_warning_50pct","Cold ischemia at 50%",                  "Match #1 has crossed the 50% cold-ischemia threshold."),
                ("patient_file_generated",    "Patient file AI-generated",              "AI patient file created with 7 records and 3 alerts."),
                ("new_donor_registered_portal","New donor registered via portal",       "A citizen registered as an organ donor via the public portal."),
            ]
            for ev, subj, body in samples:
                NotificationLog.objects.get_or_create(
                    trigger_event=ev,
                    recipient_user=doctor,
                    subject=subj,
                    defaults={
                        "recipient_email": doctor.email,
                        "body_text": body,
                        "status": "logged",
                    },
                )
            self.stdout.write(f"  notifications  ensured 5 samples for {doctor.email}")

        # ── 6) Optional: demo clinical notes + urgency flags ──────────────
        if opts.get("with_notes"):
            self._seed_clinical_notes()

        self.stdout.write(self.style.SUCCESS("Round-2 demo seed complete."))

    # ------------------------------------------------------------------
    def _seed_living_donor(self, *, donor, recipient, doctor, hospital,  # pylint: disable=unused-argument
                           kind, relationship, organs, status,
                           workup_completed, workup_total):
        app, created = LivingDonorApplication.objects.get_or_create(
            donor_patient=donor,
            intended_recipient=recipient,
            defaults={
                "kind": kind,
                "relationship_to_recipient": relationship,
                "organs_offered": organs,
                "status": status,
                "submitted_by": doctor,
            },
        )
        if not created:
            app.kind = kind
            app.relationship_to_recipient = relationship
            app.organs_offered = organs
            app.status = status
            app.save()
        # Workup items
        types = ["blood_typing", "hla", "creatinine", "ct_abdomen"][:workup_total]
        for i, t in enumerate(types):
            _wkup, _created = LivingDonorWorkup.objects.get_or_create(
                application=app, test_type=t,
                defaults={
                    "result_summary": "Within normal limits." if i < workup_completed else "",
                    "performed_by": doctor,
                    "status": "completed" if i < workup_completed else "pending",
                },
            )
        self.stdout.write(
            f"  living-donor {'+' if created else '~'} app#{app.id} donor#{donor.id} → recipient#{recipient.id} ({status})"
        )

    # ------------------------------------------------------------------
    def _seed_clinical_notes(self):
        """Seed demo clinical notes and patient urgency flags (idempotent)."""
        doctor = _doctor()
        if not doctor:
            self.stdout.write("  notes  skipped (no doctor)")
            return

        patients = list(Patient.objects.order_by("id")[:8])
        if len(patients) < 4:
            self.stdout.write("  notes  skipped (need ≥4 patients)")
            return

        # Urgency flags on the first four patients.
        urgency_map = {0: "critical", 1: "urgent", 2: "critical", 3: "urgent"}
        for idx, level in urgency_map.items():
            if idx < len(patients):
                patients[idx].urgency = level
                patients[idx].save(update_fields=["urgency"])

        notes_data = [
            (0, "critical_alert", True,
             "CRITICAL: Acute kidney rejection episode. Creatinine elevated to 8.2 mg/dL. Immediate nephrology consult ordered."),
            (0, "progress", False,
             "Patient stabilized post-dialysis. Blood pressure 135/85. Monitoring hourly."),
            (1, "general", False,
             "Routine follow-up. Patient reports mild fatigue. Labs within acceptable range."),
            (1, "procedure", False,
             "Central line placement completed. No complications. Site clean and dry."),
            (2, "critical_alert", True,
             "CRITICAL: MELD score deteriorated to 38. Status 1A criteria met. MoH notified for emergency liver allocation."),
            (2, "progress", False,
             "Liver function deteriorating. Bilirubin 12.4 mg/dL. Encephalopathy grade II observed."),
            (3, "general", False,
             "Post-transplant day 14. Tacrolimus levels therapeutic. Minor rejection markers under surveillance."),
            (4, "general", False,
             "New admission. History of Type 2 diabetes and hypertension. Nephrology referral pending."),
            (5, "followup", False,
             "Follow-up after imaging. CT shows stable lesion. No intervention required at this time."),
            (6, "procedure", False,
             "Kidney biopsy completed. Awaiting pathology results. Patient comfortable and stable."),
            (7, "general", False,
             "Discharge planning initiated. Patient recovering well. Home medications reconciled with pharmacy."),
        ]

        created = 0
        for idx, kind, is_critical, body in notes_data:
            if idx >= len(patients):
                continue
            _, made = ClinicalNote.objects.get_or_create(
                patient=patients[idx],
                kind=kind,
                body=body,
                defaults={"author": doctor, "is_critical": is_critical},
            )
            if made:
                created += 1
        self.stdout.write(
            f"  notes  +{created} clinical notes; urgency set on "
            f"{min(len(urgency_map), len(patients))} patients"
        )

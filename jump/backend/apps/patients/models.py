from django.conf import settings
from django.db import models

from apps.common.donor_status import DONOR_PATIENT_STATUS

BLOOD_TYPES = (
    ("A+", "A+"), ("A-", "A-"),
    ("B+", "B+"), ("B-", "B-"),
    ("AB+", "AB+"), ("AB-", "AB-"),
    ("O+", "O+"), ("O-", "O-"),
)

SEX_CHOICES = (("M", "Male"), ("F", "Female"))

KIND_CHOICES = (
    ("diagnosis", "Diagnosis"),
    ("medication", "Medication"),
    ("lab_result", "Lab Result"),
    ("radiology", "Radiology"),
    ("surgery", "Surgery"),
)

RELATIONSHIP_CHOICES = (
    ("spouse", "Spouse"),
    ("parent", "Parent"),
    ("child", "Child"),
    ("sibling", "Sibling"),
    ("other", "Other"),
)

URGENCY_CHOICES = (
    ("routine", "Routine"),
    ("urgent", "Urgent"),
    ("critical", "Critical"),
)

NOTE_KIND_CHOICES = (
    ("general", "General"),
    ("progress", "Progress Note"),
    ("procedure", "Procedure"),
    ("critical_alert", "Critical Alert"),
    ("followup", "Follow-up"),
)

# UNOS-style waiting-list medical urgency status (kidney/liver scope).
UNOS_STATUS_CHOICES = (
    ("1A", "Status 1A — Critical"),
    ("1B", "Status 1B — Urgent"),
    ("2", "Status 2 — Active"),
    ("7", "Status 7 — Inactive (on hold)"),
)

SEROLOGY_CHOICES = (
    ("positive", "Positive"),
    ("negative", "Negative"),
    ("unknown", "Unknown"),
)


class Patient(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="patient_record",
    )
    national_id = models.CharField(max_length=20, unique=True)
    full_name_en = models.CharField(max_length=200)
    full_name_ar = models.CharField(max_length=200, blank=True, default="")
    dob = models.DateField()
    blood_type = models.CharField(max_length=4, choices=BLOOD_TYPES)
    sex = models.CharField(max_length=1, choices=SEX_CHOICES)
    governorate = models.CharField(max_length=64)
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    hospital = models.ForeignKey(
        "accounts.Hospital", on_delete=models.SET_NULL, null=True, blank=True, related_name="patients"
    )
    # Donor-pathway state machine (Round 2). Default for every patient is
    # ``admitted``; advanced by the brain-death checklist screen, the
    # donor-registration wizard, and the MoH coordination screen.
    donor_status = models.CharField(
        max_length=32,
        choices=DONOR_PATIENT_STATUS,
        default="admitted",
        blank=True,
    )
    # Set when a citizen who pre-registered through the public donor portal
    # is later admitted as a patient. Lets staff see a green-banner alert
    # ("This patient is a registered organ donor") on the patient detail.
    is_pre_registered_donor = models.BooleanField(default=False)
    pre_registration_qr_token = models.CharField(max_length=64, blank=True, default="")
    # Round 3: brain-death assessment lock. Once a doctor or hospital
    # coordinator assigns two neurologists, only those two users may write
    # to the patient's BrainDeathConfirmation record. The lock auto-clears
    # when the confirmation is marked is_complete.
    brain_death_assessment_locked = models.BooleanField(default=False)
    assigned_neurologist_1 = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="brain_death_assignments_as_n1",
    )
    assigned_neurologist_2 = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="brain_death_assignments_as_n2",
    )
    urgency = models.CharField(
        max_length=10, choices=URGENCY_CHOICES, default="routine"
    )

    # ── UNOS-style clinical / waiting-list profile (kidney + liver scope) ──
    # All optional so the migration is safe on existing rows. Populated by
    # the seed_all command and by clinical workflows.
    weight_kg = models.FloatField(null=True, blank=True)
    height_cm = models.FloatField(null=True, blank=True)
    primary_diagnosis = models.CharField(max_length=200, blank=True, default="")
    secondary_diagnoses = models.JSONField(default=list, blank=True)
    gfr = models.FloatField(null=True, blank=True)               # mL/min/1.73m²
    meld_score = models.IntegerField(null=True, blank=True)      # liver
    pra_percentage = models.FloatField(null=True, blank=True)    # sensitization 0–100
    current_medications = models.JSONField(default=list, blank=True)
    allergies = models.JSONField(default=list, blank=True)
    insurance_number = models.CharField(max_length=40, blank=True, default="")
    referring_physician = models.CharField(max_length=200, blank=True, default="")
    registration_date = models.DateField(null=True, blank=True)
    dialysis_start_date = models.DateField(null=True, blank=True)
    unos_status = models.CharField(
        max_length=2, choices=UNOS_STATUS_CHOICES, blank=True, default=""
    )
    waiting_list_since = models.DateField(null=True, blank=True)
    transplant_history = models.BooleanField(default=False)
    transplant_history_date = models.DateField(null=True, blank=True)
    last_crossmatch_date = models.DateField(null=True, blank=True)
    # HLA typing stored as {"A": [...], "B": [...], "C": [...], "DR": [...], "DQ": [...]}.
    hla_typing = models.JSONField(default=dict, blank=True)
    cmv_status = models.CharField(max_length=10, choices=SEROLOGY_CHOICES, blank=True, default="")
    ebv_status = models.CharField(max_length=10, choices=SEROLOGY_CHOICES, blank=True, default="")
    hepatitis_b_surface_ag = models.CharField(max_length=10, choices=SEROLOGY_CHOICES, blank=True, default="")
    hepatitis_c_ab = models.CharField(max_length=10, choices=SEROLOGY_CHOICES, blank=True, default="")
    hiv_ab = models.CharField(max_length=10, choices=SEROLOGY_CHOICES, blank=True, default="")
    # Monthly eGFR readings, list of {"month": "YYYY-MM", "value": float}.
    egfr_trend = models.JSONField(default=list, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["urgency"], name="patient_urgency_idx"),
        ]

    def __str__(self):
        return f"{self.full_name_en} ({self.national_id})"


class MedicalHistoryEntry(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="history")
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    title = models.CharField(max_length=200)
    body = models.TextField(blank=True, default="")
    recorded_at = models.DateTimeField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )

    class Meta:
        ordering = ["-recorded_at"]


class ClinicalNote(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="clinical_notes")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
        related_name="authored_notes",
    )
    kind = models.CharField(max_length=16, choices=NOTE_KIND_CHOICES, default="general")
    body = models.TextField()
    is_critical = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["patient", "-created_at"],
                name="clinnote_patient_created_idx",
            ),
            models.Index(fields=["is_critical"], name="clinnote_is_critical_idx"),
        ]

    def __str__(self):
        return f"{self.kind} — {self.patient}"


TRANSPLANT_ORGAN_CHOICES = (
    ("kidney", "Kidney"),
    ("liver", "Liver"),
)

TRANSPLANT_DONOR_SOURCE = (
    ("deceased", "Deceased Donor"),
    ("living", "Living Donor"),
)


class TransplantProfile(models.Model):
    """Post-transplant clinical record for a recipient.

    Captures the transplant event plus the latest graft-monitoring labs that
    the graft-health scoring engine consumes. Scope is KIDNEY + LIVER only.
    One profile per patient (a patient may have at most one functioning graft
    tracked here for the demo).
    """

    patient = models.OneToOneField(
        Patient, on_delete=models.CASCADE, related_name="transplant_profile"
    )
    organ = models.CharField(max_length=16, choices=TRANSPLANT_ORGAN_CHOICES)
    transplant_date = models.DateField(null=True, blank=True)
    donor_source = models.CharField(
        max_length=16, choices=TRANSPLANT_DONOR_SOURCE, default="deceased"
    )
    donor_age = models.IntegerField(null=True, blank=True)
    hla_mismatches = models.IntegerField(null=True, blank=True)  # 0–6
    cold_ischemia_hours = models.FloatField(null=True, blank=True)
    immunosuppression = models.JSONField(default=list, blank=True)

    # ── Graft-monitoring labs (latest values) ──
    # Kidney:
    baseline_creatinine = models.FloatField(null=True, blank=True)  # mg/dL, nadir post-Tx
    current_creatinine = models.FloatField(null=True, blank=True)   # mg/dL
    current_egfr = models.FloatField(null=True, blank=True)         # mL/min/1.73m²
    # Liver:
    current_bilirubin = models.FloatField(null=True, blank=True)    # mg/dL
    current_alt = models.FloatField(null=True, blank=True)          # U/L
    current_ast = models.FloatField(null=True, blank=True)          # U/L
    current_albumin = models.FloatField(null=True, blank=True)      # g/dL
    current_inr = models.FloatField(null=True, blank=True)          # INR
    # Shared immunosuppression monitoring:
    tacrolimus_level = models.FloatField(null=True, blank=True)     # ng/mL trough
    rejection_episodes = models.IntegerField(default=0)
    last_biopsy_date = models.DateField(null=True, blank=True)
    last_labs_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-transplant_date"]

    def __str__(self):
        return f"{self.get_organ_display()} transplant — {self.patient}"


class Relative(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, related_name="relatives")
    full_name = models.CharField(max_length=200)
    relationship = models.CharField(max_length=16, choices=RELATIONSHIP_CHOICES)
    phone = models.CharField(max_length=20, blank=True, default="")
    national_id = models.CharField(max_length=20, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["relationship", "full_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["patient", "national_id"],
                condition=~models.Q(national_id=""),
                name="uniq_relative_patient_nid_when_present",
            ),
        ]

    def __str__(self):
        return f"{self.full_name} ({self.get_relationship_display()}) — {self.patient}"

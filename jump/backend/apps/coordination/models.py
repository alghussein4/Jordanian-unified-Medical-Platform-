from django.conf import settings
from django.db import models

# Re-exported here for any caller that prefers the spec-canonical location.
from apps.common.donor_status import DONOR_PATIENT_STATUS  # noqa: F401 pylint: disable=unused-import


DONOR_KIND = (
    # Legacy value kept for backward compatibility — treat as deceased_brain.
    ("deceased", "Deceased (legacy)"),
    ("deceased_brain", "Deceased — Brain Death"),
    ("deceased_cardiac", "Deceased — Cardiac Death (DCD)"),
    ("living", "Living"),
    ("pre_registered", "Pre-Registered (Portal)"),
)
DONOR_STATUS = (
    ("pending", "Pending"),
    ("consented", "Consented"),
    ("unavailable", "Unavailable"),
)
# MoH review state for a registered donor, orthogonal to the clinical/consent
# `status` above. A newly registered donor sits in "awaiting_moh" until the
# Ministry of Health approves or rejects it, mirroring the living-donor flow.
DONOR_MOH_REVIEW_STATUS = (
    ("awaiting_moh", "Awaiting MoH"),
    ("moh_approved", "MoH Approved"),
    ("moh_rejected", "MoH Rejected"),
)
URGENCY = (
    ("routine", "Routine"),
    ("urgent", "Urgent"),
    ("critical", "Critical"),
)
MATCH_STATUS = (
    ("proposed", "Proposed"),
    ("awaiting_moh", "Awaiting MoH"),
    ("awaiting_family", "Awaiting Family"),
    ("approved", "Approved"),
    ("connected", "Connected"),
    ("expired", "No longer viable"),
    ("cancelled", "Cancelled"),
)
ORGAN = (
    ("kidney", "Kidney"),
    ("liver", "Liver"),
)

# Deceased-donor cause of death (UNOS-style categories).
CAUSE_OF_DEATH_CHOICES = (
    ("cva", "Cerebrovascular Accident / Stroke"),
    ("tbi", "Traumatic Brain Injury"),
    ("anoxia", "Anoxia"),
    ("cns_tumor", "CNS Tumor"),
    ("other", "Other"),
)

CONSENT_TYPE_CHOICES = (
    ("registry", "National Donor Registry"),
    ("family", "Family Authorization"),
    ("donor_card", "Signed Donor Card"),
)

DONOR_SEX_CHOICES = (("M", "Male"), ("F", "Female"))

DONOR_BLOOD_TYPES = (
    ("A+", "A+"), ("A-", "A-"),
    ("B+", "B+"), ("B-", "B-"),
    ("AB+", "AB+"), ("AB-", "AB-"),
    ("O+", "O+"), ("O-", "O-"),
)

SEROLOGY_CHOICES = (
    ("positive", "Positive"),
    ("negative", "Negative"),
    ("unknown", "Unknown"),
)


class Donor(models.Model):
    kind = models.CharField(max_length=24, choices=DONOR_KIND, default="deceased_brain")
    patient = models.ForeignKey("patients.Patient", on_delete=models.SET_NULL, null=True, blank=True)
    status = models.CharField(max_length=16, choices=DONOR_STATUS, default="pending")
    registered_at = models.DateTimeField(auto_now_add=True)
    organs_pledged = models.JSONField(default=list, blank=True)
    registering_hospital = models.ForeignKey(
        "accounts.Hospital", on_delete=models.SET_NULL, null=True, blank=True
    )
    attending_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    notes = models.TextField(blank=True, default="")

    # ── MoH review workflow ──
    # A registered donor is held in "awaiting_moh" until the Ministry of Health
    # reviews and approves/rejects it. This is separate from the clinical
    # `status` (consent/availability) above.
    moh_review_status = models.CharField(
        max_length=16, choices=DONOR_MOH_REVIEW_STATUS, default="awaiting_moh",
    )
    moh_decision_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="donor_decisions",
    )
    moh_decision_note = models.TextField(blank=True, default="")
    moh_decision_at = models.DateTimeField(null=True, blank=True)

    # ── Allocation-scoring clinical fields ──
    # All optional. Required only if the donor is being evaluated for KDPI
    # (kidney allocation). Liver allocation is recipient-driven (MELD-Na),
    # so most of these don't affect liver ranking — only donor blood type
    # via `patient.blood_type` and DCD-status via `kind` matter for liver.
    donor_age = models.IntegerField(null=True, blank=True)
    donor_height_cm = models.FloatField(null=True, blank=True)
    donor_weight_kg = models.FloatField(null=True, blank=True)
    donor_ethnicity_african = models.BooleanField(default=False)
    donor_hypertension = models.BooleanField(default=False)
    donor_diabetes = models.BooleanField(default=False)
    donor_cod_cva = models.BooleanField(default=False)  # Cerebrovascular accident
    donor_serum_creatinine = models.FloatField(null=True, blank=True)  # mg/dL
    donor_hcv_positive = models.BooleanField(default=False)
    # HLA tissue type for crossmatch. Stored as
    # {"A": ["A1","A2"], "B": ["B7","B8"], "DR": ["DR15","DR4"]}.
    donor_hla_profile = models.JSONField(default=dict, blank=True)

    # ── Donor's own identity (Issue 5) ──
    # A donor is registered as a person in their own right rather than being
    # selected from the patient list. All optional so existing rows (which
    # link to a Patient) remain valid.
    full_name = models.CharField(max_length=200, blank=True, default="")
    national_id = models.CharField(max_length=20, blank=True, default="")
    dob = models.DateField(null=True, blank=True)
    sex = models.CharField(max_length=1, choices=DONOR_SEX_CHOICES, blank=True, default="")
    blood_type = models.CharField(max_length=4, choices=DONOR_BLOOD_TYPES, blank=True, default="")
    nationality = models.CharField(max_length=64, blank=True, default="Jordanian")

    # ── UNOS-style deceased-donor clinical detail ──
    cause_of_death = models.CharField(
        max_length=16, choices=CAUSE_OF_DEATH_CHOICES, blank=True, default=""
    )
    brain_death_declared_at = models.DateTimeField(null=True, blank=True)
    cold_ischemia_start = models.DateTimeField(null=True, blank=True)
    # Per-organ viability score 0–100, e.g. {"kidney": 88, "liver": 74}.
    organ_viability_scores = models.JSONField(default=dict, blank=True)
    procurement_hospital = models.ForeignKey(
        "accounts.Hospital",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="procured_donors",
    )
    extraction_team_lead = models.CharField(max_length=200, blank=True, default="")
    consent_type = models.CharField(
        max_length=16, choices=CONSENT_TYPE_CHOICES, blank=True, default=""
    )
    family_contact_name = models.CharField(max_length=200, blank=True, default="")
    family_contact_phone = models.CharField(max_length=40, blank=True, default="")
    # Serology (donor_hcv_positive above kept for KDPI back-compat).
    donor_cmv_status = models.CharField(max_length=10, choices=SEROLOGY_CHOICES, blank=True, default="")
    donor_ebv_status = models.CharField(max_length=10, choices=SEROLOGY_CHOICES, blank=True, default="")
    donor_hbsag = models.CharField(max_length=10, choices=SEROLOGY_CHOICES, blank=True, default="")
    donor_hiv_ab = models.CharField(max_length=10, choices=SEROLOGY_CHOICES, blank=True, default="")

    class Meta:
        ordering = ["-registered_at"]

    @property
    def is_dcd(self):
        """Donation after Circulatory Death — affects KDPI and cold ischemia limits."""
        return self.kind == "deceased_cardiac"


class WaitingListEntry(models.Model):
    recipient_patient = models.ForeignKey("patients.Patient", on_delete=models.CASCADE, related_name="waiting_entries")
    organ_needed = models.CharField(max_length=16, choices=ORGAN)
    urgency = models.CharField(max_length=16, choices=URGENCY, default="routine")
    hla_profile = models.JSONField(default=dict, blank=True)
    listed_at = models.DateTimeField(auto_now_add=True)
    hospital = models.ForeignKey(
        "accounts.Hospital", on_delete=models.SET_NULL, null=True, blank=True
    )

    # ── Clinical scoring inputs (all optional) ──
    # Kidney-only (KAS / EPTS):
    #   cpra is sensitization (0–100). dialysis_start_date drives wait time.
    cpra = models.FloatField(null=True, blank=True)
    dialysis_start_date = models.DateField(null=True, blank=True)
    prior_solid_organ_transplant = models.BooleanField(default=False)
    diabetes = models.BooleanField(default=False)

    # Liver-only (MELD-Na / PELD):
    #   labs in standard clinical units. If `liver_status_1a` is true the
    #   recipient is automatically top priority (fulminant liver failure).
    #   `liver_hcc_exception_points` lets a coordinator add points for
    #   hepatocellular carcinoma per the standard exception protocol.
    lab_bilirubin = models.FloatField(null=True, blank=True)        # mg/dL
    lab_inr = models.FloatField(null=True, blank=True)              # INR
    lab_creatinine = models.FloatField(null=True, blank=True)       # mg/dL
    lab_sodium = models.FloatField(null=True, blank=True)           # mEq/L
    lab_albumin = models.FloatField(null=True, blank=True)          # g/dL
    on_dialysis = models.BooleanField(default=False)
    liver_status_1a = models.BooleanField(default=False)
    liver_hcc_exception_points = models.IntegerField(null=True, blank=True)
    labs_updated_at = models.DateTimeField(null=True, blank=True)

    # Common physical fields (used for KDPI body-size matching when present).
    height_cm = models.FloatField(null=True, blank=True)
    weight_kg = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["urgency", "listed_at"]


class Match(models.Model):
    donor = models.ForeignKey(Donor, on_delete=models.CASCADE, related_name="matches")
    waiting_list_entry = models.ForeignKey(
        WaitingListEntry, on_delete=models.CASCADE, related_name="matches"
    )
    organ = models.CharField(max_length=16, choices=ORGAN)
    compatibility_score = models.FloatField(default=0.0)
    cold_ischemia_window_seconds = models.IntegerField(default=0)
    time_remaining_seconds = models.IntegerField(default=0)
    status = models.CharField(max_length=24, choices=MATCH_STATUS, default="proposed")
    created_at = models.DateTimeField(auto_now_add=True)
    approved_by_moh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_matches",
    )

    class Meta:
        ordering = ["-created_at"]


class FamilyConsentPackage(models.Model):
    donor = models.ForeignKey(Donor, on_delete=models.CASCADE, related_name="consent_packages")
    package_text = models.TextField()
    fatwa_refs = models.JSONField(default=list, blank=True)
    generated_at = models.DateTimeField(auto_now_add=True)


class TransplantReadinessScore(models.Model):
    match = models.OneToOneField(Match, on_delete=models.CASCADE, related_name="readiness")
    blood_supply_ok = models.BooleanField(default=False)
    icu_bed_ok = models.BooleanField(default=False)
    surgical_team_ok = models.BooleanField(default=False)
    recipient_prepped_ok = models.BooleanField(default=False)
    computed_at = models.DateTimeField(auto_now=True)

    @property
    def score(self):
        return sum([self.blood_supply_ok, self.icu_bed_ok, self.surgical_team_ok, self.recipient_prepped_ok])


# ──────────────────────────────────────────────────────────────────────────
#  Round 2: donor pathway expansion
# ──────────────────────────────────────────────────────────────────────────

APNEA_RESULT_CHOICES = (
    ("pass", "Pass"),
    ("fail", "Fail"),
    ("pending", "Pending"),
)


class BrainDeathConfirmation(models.Model):
    """Two-neurologist brain-death confirmation per Jordanian protocol."""

    patient = models.OneToOneField(
        "patients.Patient",
        on_delete=models.CASCADE,
        related_name="brain_death",
    )
    confirmed_by_neurologist_1 = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="bd_confirms_1",
    )
    confirmed_at_1 = models.DateTimeField(null=True, blank=True)
    confirmed_by_neurologist_2 = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="bd_confirms_2",
    )
    confirmed_at_2 = models.DateTimeField(null=True, blank=True)
    apnea_test_result = models.CharField(
        max_length=16, choices=APNEA_RESULT_CHOICES, default="pending"
    )
    gcs_score = models.IntegerField(null=True, blank=True)
    time_of_declaration = models.DateTimeField(null=True, blank=True)
    certifying_hospital = models.ForeignKey(
        "accounts.Hospital",
        on_delete=models.SET_NULL,
        null=True, blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_complete(self):
        # All clinical criteria must be present AND the two confirming
        # neurologists must be distinct people. GCS must be ≤ 8 (deep coma).
        if not (
            self.confirmed_at_1
            and self.confirmed_at_2
            and self.apnea_test_result == "pass"
            and self.time_of_declaration is not None
        ):
            return False
        if self.gcs_score is None or self.gcs_score > 8:
            return False
        n1 = self.confirmed_by_neurologist_1_id
        n2 = self.confirmed_by_neurologist_2_id
        if not n1 or not n2 or n1 == n2:
            return False
        return True


LIVING_DONOR_STATUS = (
    ("applied", "Applied"),
    ("workup_in_progress", "Workup In Progress"),
    ("workup_complete", "Workup Complete"),
    ("submitted_to_moh", "Submitted to MoH"),
    ("moh_approved", "MoH Approved"),
    ("moh_rejected", "MoH Rejected"),
    ("surgery_scheduled", "Surgery Scheduled"),
    ("completed", "Completed"),
    ("withdrawn", "Withdrawn"),
)

LIVING_DONOR_KIND = (
    ("directed", "Directed — to a specific recipient"),
    ("altruistic", "Altruistic — matched by MoH"),
)


class LivingDonorApplication(models.Model):
    donor_patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.CASCADE,
        related_name="living_donor_applications",
    )
    kind = models.CharField(
        max_length=16, choices=LIVING_DONOR_KIND, default="directed"
    )
    intended_recipient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="directed_donor_applications",
    )
    # Round 4 Patch A: directed living donors and their intended recipient may
    # not yet exist in JUMP as Patient records, so we accept free-text here.
    # The MoH coordinator can link a Patient FK after approval if/when one is
    # registered. This field is the canonical recipient name on the form;
    # `intended_recipient` (FK) is now optional and used only when the
    # recipient is already in the system.
    intended_recipient_name = models.CharField(max_length=200, blank=True, default="")
    relationship_to_recipient = models.CharField(max_length=64, blank=True, default="")
    organs_offered = models.JSONField(default=list)
    status = models.CharField(
        max_length=24, choices=LIVING_DONOR_STATUS, default="applied"
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="ld_submissions",
    )
    moh_decision_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="ld_decisions",
    )
    moh_decision_note = models.TextField(blank=True, default="")
    jcotd_approval_number = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class LivingDonorWorkup(models.Model):
    WORKUP_TYPES = (
        ("blood_typing", "Blood Typing"),
        ("hla", "HLA Tissue Typing"),
        ("creatinine", "Creatinine / GFR"),
        ("ct_abdomen", "CT Abdomen"),
        ("ultrasound_kidney", "Kidney Ultrasound"),
        ("ultrasound_liver", "Liver Ultrasound"),
        ("cardiac_echo", "Cardiac Echo"),
        ("psychological", "Psychological Evaluation"),
        ("other", "Other"),
    )
    WORKUP_STATUS = (
        ("pending", "Pending"),
        ("completed", "Completed"),
        ("flagged", "Flagged — requires review"),
    )

    application = models.ForeignKey(
        LivingDonorApplication,
        on_delete=models.CASCADE,
        related_name="workup_items",
    )
    test_type = models.CharField(max_length=24, choices=WORKUP_TYPES)
    result_summary = models.TextField(blank=True, default="")
    result_file = models.FileField(upload_to="workup/", null=True, blank=True)
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
    )
    performed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=WORKUP_STATUS, default="pending")

    class Meta:
        ordering = ["test_type"]


# ──────────────────────────────────────────────────────────────────────────
#  Round 4: lightweight Living-Donor Profile (separate from the multi-step
#  LivingDonorApplication workflow above). This is the simple "register a
#  living donor in 30 seconds" form available from the new Living Donors
#  sidebar item.
# ──────────────────────────────────────────────────────────────────────────

LIVING_DONOR_PROFILE_ORGAN = (
    ("kidney", "Kidney"),
    ("liver_partial", "Liver (partial)"),
)

LIVING_DONOR_PROFILE_STATUS = (
    ("pending", "Pending review"),
    ("approved", "Approved"),
    ("rejected", "Rejected"),
)


class LivingDonorProfile(models.Model):
    """Quick-register form for a living donor at a hospital."""

    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.CASCADE,
        related_name="living_donor_profiles",
    )
    recipient_name = models.CharField(max_length=200)
    recipient_relationship = models.CharField(max_length=80)
    organ_offered = models.CharField(
        max_length=24, choices=LIVING_DONOR_PROFILE_ORGAN, default="kidney",
    )
    status = models.CharField(
        max_length=16, choices=LIVING_DONOR_PROFILE_STATUS, default="pending",
    )
    notes = models.TextField(blank=True, default="")
    hospital = models.ForeignKey(
        "accounts.Hospital",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="living_donor_profiles",
    )
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="registered_living_donor_profiles",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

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
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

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

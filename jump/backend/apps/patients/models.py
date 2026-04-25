from django.conf import settings
from django.db import models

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


class Patient(models.Model):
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

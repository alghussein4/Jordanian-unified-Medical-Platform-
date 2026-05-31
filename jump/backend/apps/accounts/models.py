from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models


SECTOR_CHOICES = (
    ("military", "Military"),
    ("public", "Public (MoH)"),
    ("university", "University"),
    ("private", "Private"),
    ("independent", "Independent"),
)

# Allowed entries inside Hospital.organs_authorized JSON list
SUPPORTED_ORGANS = (
    "kidney", "liver",
)


class Hospital(models.Model):
    name_en = models.CharField(max_length=200)
    name_ar = models.CharField(max_length=200, blank=True, default="")
    governorate = models.CharField(max_length=64)
    city = models.CharField(max_length=100, default="", blank=True)
    sector = models.CharField(
        max_length=20, choices=SECTOR_CHOICES, default="public"
    )
    is_transplant_authorized = models.BooleanField(default=False)
    organs_authorized = models.JSONField(default=list, blank=True)
    # Jordan's heart program is currently dormant — must remain False until
    # an MoH admin explicitly turns it on.
    heart_program_active = models.BooleanField(default=False)
    # True = data sourced from a secondary reference and must be confirmed
    # with the hospital before going to production.
    needs_verification = models.BooleanField(default=False)
    lat = models.FloatField(default=0.0)
    lng = models.FloatField(default=0.0)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name_en


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("Email is required")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("role", "MOH")
        return self.create_user(email, password, **extra)


ROLE_CHOICES = (
    ("DOCTOR", "Doctor"),
    ("LAB_TECH", "Lab Technician"),
    ("NURSE", "Nurse"),
    ("RADIOLOGIST", "Radiologist"),
    ("NEUROLOGIST", "Neurologist"),
    ("HOSPITAL_COORDINATOR", "Hospital Transplant Coordinator"),
    ("MOH", "Ministry of Health Coordinator"),
    ("PATIENT", "Patient"),
)

# Hospital-staff roles that must be associated with a Hospital at creation
# time and are subject to hospital scoping in querysets.
HOSPITAL_STAFF_ROLES = {
    "DOCTOR", "LAB_TECH", "NURSE", "RADIOLOGIST", "NEUROLOGIST",
    "HOSPITAL_COORDINATOR",
}


class User(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=200)
    # Auto-generated display handle (FirstnameLastinitial, conflict-suffixed).
    # Login remains email-based; this is informational only. Nullable so the
    # uniqueness constraint tolerates legacy rows until backfilled.
    username = models.CharField(max_length=40, unique=True, null=True, blank=True)
    # max_length 32 accommodates HOSPITAL_COORDINATOR (20 chars) + headroom.
    role = models.CharField(max_length=32, choices=ROLE_CHOICES, default="DOCTOR")
    hospital = models.ForeignKey(
        Hospital, on_delete=models.SET_NULL, null=True, blank=True, related_name="staff"
    )
    moh_id = models.CharField(max_length=64, blank=True, default="")
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    objects = UserManager()

    def save(self, *args, **kwargs):
        if not self.username and self.full_name:
            from .utils import generate_unique_username

            self.username = generate_unique_username(self.full_name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.email


class MohHospitalAssignment(models.Model):
    """One MoH coordinator can oversee multiple hospitals; one hospital can
    have multiple coordinators (primary + backup)."""

    moh_user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        limit_choices_to={"role": "MOH"},
        related_name="hospital_assignments",
    )
    hospital = models.ForeignKey(
        Hospital, on_delete=models.CASCADE, related_name="moh_assignments"
    )
    is_primary = models.BooleanField(default=True)
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("moh_user", "hospital")
        ordering = ["-is_primary", "hospital__name_en"]

    def __str__(self):
        return f"{self.moh_user.email} → {self.hospital.name_en}"

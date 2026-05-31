import secrets
from django.db import models


def _gen_token():
    return secrets.token_urlsafe(16)


def _gen_verification_token():
    return secrets.token_urlsafe(32)


CATEGORIES = (
    ("religious", "Religious"),
    ("medical", "Medical"),
    ("legal", "Legal"),
    ("process", "Process"),
)


class DonorRegistration(models.Model):
    national_id = models.CharField(max_length=20, unique=True)
    full_name = models.CharField(max_length=200)
    email = models.EmailField()
    dob = models.DateField(null=True, blank=True)
    organs_pledged = models.JSONField(default=list, blank=True)
    signed_at = models.DateTimeField(auto_now_add=True)
    qr_token = models.CharField(max_length=32, unique=True, default=_gen_token)
    family_notified = models.BooleanField(default=False)
    family_email = models.EmailField(blank=True, default="")
    email_confirmed = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False)
    verification_token = models.CharField(
        max_length=64, unique=True, default=_gen_verification_token
    )
    coordination_donor = models.OneToOneField(
        "coordination.Donor",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="portal_registration",
    )

    class Meta:
        ordering = ["-signed_at"]


class PortalFAQ(models.Model):
    question_en = models.CharField(max_length=512)
    question_ar = models.CharField(max_length=512, blank=True, default="")
    answer_en = models.TextField()
    answer_ar = models.TextField(blank=True, default="")
    category = models.CharField(max_length=16, choices=CATEGORIES, default="medical")

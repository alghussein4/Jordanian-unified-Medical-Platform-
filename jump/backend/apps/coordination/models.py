from django.conf import settings
from django.db import models

DONOR_KIND = (
    ("deceased", "Deceased"),
    ("living", "Living"),
    ("pre_registered", "Pre-Registered"),
)
DONOR_STATUS = (
    ("pending", "Pending"),
    ("consented", "Consented"),
    ("unavailable", "Unavailable"),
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
    ("expired", "Expired"),
    ("cancelled", "Cancelled"),
)
ORGAN = (
    ("heart", "Heart"),
    ("liver", "Liver"),
    ("kidney", "Kidney"),
    ("lungs", "Lungs"),
    ("pancreas", "Pancreas"),
    ("cornea", "Cornea"),
)


class Donor(models.Model):
    kind = models.CharField(max_length=16, choices=DONOR_KIND, default="deceased")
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

    class Meta:
        ordering = ["-registered_at"]


class WaitingListEntry(models.Model):
    recipient_patient = models.ForeignKey("patients.Patient", on_delete=models.CASCADE, related_name="waiting_entries")
    organ_needed = models.CharField(max_length=16, choices=ORGAN)
    urgency = models.CharField(max_length=16, choices=URGENCY, default="routine")
    hla_profile = models.JSONField(default=dict, blank=True)
    listed_at = models.DateTimeField(auto_now_add=True)
    hospital = models.ForeignKey(
        "accounts.Hospital", on_delete=models.SET_NULL, null=True, blank=True
    )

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

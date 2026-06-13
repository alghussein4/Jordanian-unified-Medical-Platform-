from django.conf import settings
from django.db import models


TRIGGER_EVENTS = (
    ("lab_result_uploaded",         "Lab result uploaded"),
    ("imaging_result_uploaded",     "Imaging result uploaded"),
    ("radiology_report_signed",     "Radiology report signed"),
    ("donor_case_submitted_to_moh", "Donor case submitted to MoH"),
    ("match_proposed_by_moh",       "Match proposed by MoH"),
    ("harvest_approved",            "Harvest approved"),
    ("harvest_rejected",            "Harvest rejected"),
    ("cold_ischemia_warning_50pct", "Cold ischemia at 50%"),
    ("cold_ischemia_warning_20pct", "Cold ischemia at 20% — URGENT"),
    ("family_consent_package_ready","Family consent package ready"),
    ("living_donor_moh_approved",   "Living donor MoH approved"),
    ("living_donor_moh_rejected",   "Living donor MoH rejected"),
    ("donor_moh_approved",          "Donor approved by MoH"),
    ("donor_moh_rejected",          "Donor rejected by MoH"),
    ("new_donor_registered_portal", "New donor registered via portal"),
    ("patient_file_generated",      "Patient file AI-generated"),
    ("neurologist_assessment_requested", "Neurologist assessment requested"),
)


class NotificationLog(models.Model):
    trigger_event = models.CharField(max_length=64, choices=TRIGGER_EVENTS)
    case_id = models.IntegerField(null=True, blank=True)
    case_type = models.CharField(max_length=32, blank=True, default="")
    sender_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="sent_notifications",
    )
    recipient_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="received_notifications",
    )
    recipient_email = models.EmailField()
    subject = models.CharField(max_length=200)
    body_text = models.TextField()
    sent_at = models.DateTimeField(auto_now_add=True)
    # status: "logged" (round 2 — DB only), "sent" (round 3 — real email),
    # "read" (recipient acknowledged via the bell dropdown).
    status = models.CharField(max_length=16, default="logged")
    error_msg = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-sent_at"]

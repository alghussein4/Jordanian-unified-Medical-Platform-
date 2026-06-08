from django.conf import settings
from django.db import models

DOC_KIND = (
    ("prescription", "Prescription"),
    ("lab_report", "Lab Report"),
    ("radiology_report", "Radiology Report"),
    ("imaging", "Imaging"),
)
DOC_STATUS = (
    ("uploaded", "Uploaded"),
    ("processing", "Processing"),
    ("processed", "Processed"),
    ("failed", "Failed"),
)
ORGAN = (
    ("kidney", "Kidney"),
    ("liver", "Liver"),
)
VERDICT = (
    ("suitable", "Suitable"),
    ("caution", "Caution"),
    ("not_suitable", "Not Suitable"),
)


class Document(models.Model):
    patient = models.ForeignKey("patients.Patient", on_delete=models.CASCADE, related_name="documents")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    file = models.FileField(upload_to="documents/", null=True, blank=True)
    kind = models.CharField(max_length=24, choices=DOC_KIND, default="lab_report")
    status = models.CharField(max_length=16, choices=DOC_STATUS, default="uploaded")
    ocr_started_at = models.DateTimeField(null=True, blank=True)
    ocr_completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # Added by OCR + RAG feature
    raw_text = models.TextField(blank=True, default="")
    organ_focus = models.CharField(
        max_length=16,
        choices=[("kidney", "Kidney"), ("liver", "Liver"), ("other", "Other")],
        default="other",
        blank=True,
    )
    # Set when any extracted field came back with confidence < 0.75, so the
    # assigned doctor sees an "unclear extraction — please verify" badge.
    has_unclear_fields = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]


class ExtractedField(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="extracted_fields")
    field_key = models.CharField(max_length=64)
    field_value = models.CharField(max_length=512)
    confidence = models.FloatField(default=0.0)
    # Where the value came from: "huggingface" (real inference) or "mock".
    source = models.CharField(max_length=24, default="mock")


class ImagingFinding(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="imaging_findings")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    severity = models.CharField(max_length=24, default="info")
    confidence = models.FloatField(default=0.0)


class OrganViabilityAssessment(models.Model):
    patient = models.ForeignKey("patients.Patient", on_delete=models.CASCADE, related_name="viability")
    source_document = models.ForeignKey(Document, on_delete=models.SET_NULL, null=True, blank=True)
    organ = models.CharField(max_length=16, choices=ORGAN)
    verdict = models.CharField(max_length=16, choices=VERDICT)
    rationale = models.TextField(blank=True, default="")
    confidence = models.FloatField(default=0.0)
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["organ"]


class ReportChunk(models.Model):
    """A 200-word chunk of an OCR'd report, stored with its 768-dim S-PubMedBERT
    embedding so we can do per-patient semantic retrieval for RAG."""
    document = models.ForeignKey(
        Document, on_delete=models.CASCADE, related_name="chunks"
    )
    chunk_index = models.IntegerField(default=0)
    text = models.TextField()
    embedding_json = models.JSONField(null=True, blank=True)  # fallback when pgvector not installed
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["chunk_index"]

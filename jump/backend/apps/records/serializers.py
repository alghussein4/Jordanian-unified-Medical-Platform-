from rest_framework import serializers
from .models import Document, ExtractedField, ImagingFinding, OrganViabilityAssessment


class ExtractedFieldSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExtractedField
        fields = ("id", "field_key", "field_value", "confidence")


class ImagingFindingSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImagingFinding
        fields = ("id", "title", "description", "severity", "confidence")


class DocumentSerializer(serializers.ModelSerializer):
    extracted_fields = ExtractedFieldSerializer(many=True, read_only=True)
    imaging_findings = ImagingFindingSerializer(many=True, read_only=True)

    class Meta:
        model = Document
        fields = (
            "id",
            "patient",
            "kind",
            "status",
            "file",
            "ocr_started_at",
            "ocr_completed_at",
            "created_at",
            "extracted_fields",
            "imaging_findings",
        )
        read_only_fields = ("patient", "status", "ocr_started_at", "ocr_completed_at", "created_at")


class OrganViabilityAssessmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrganViabilityAssessment
        fields = (
            "id",
            "patient",
            "source_document",
            "organ",
            "verdict",
            "rationale",
            "confidence",
            "generated_at",
        )

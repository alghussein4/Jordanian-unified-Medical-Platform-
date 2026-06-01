from rest_framework import serializers
from .models import Document, ExtractedField, ImagingFinding, OrganViabilityAssessment, ReportChunk


class ExtractedFieldSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExtractedField
        fields = ("id", "field_key", "field_value", "confidence", "source")


class ImagingFindingSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImagingFinding
        fields = ("id", "title", "description", "severity", "confidence")


class ReportChunkSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReportChunk
        fields = ("id", "chunk_index", "text")


class DocumentSerializer(serializers.ModelSerializer):
    extracted_fields = ExtractedFieldSerializer(many=True, read_only=True)
    imaging_findings = ImagingFindingSerializer(many=True, read_only=True)
    chunks = ReportChunkSerializer(many=True, read_only=True)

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
            "raw_text",
            "organ_focus",
            "has_unclear_fields",
            "extracted_fields",
            "imaging_findings",
            "chunks",
        )
        read_only_fields = (
            "patient", "status", "ocr_started_at", "ocr_completed_at",
            "created_at", "raw_text", "organ_focus", "has_unclear_fields",
        )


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

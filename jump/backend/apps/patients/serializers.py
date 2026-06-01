import re

from rest_framework import serializers

from apps.accounts.models import Hospital
from apps.records.models import ExtractedField

from .models import ClinicalNote, MedicalHistoryEntry, Patient, Relative


# ── Round 3: shared field validators ──────────────────────────────────────
RX_NID = re.compile(r"^\d{10}$")
RX_EN  = re.compile(r"^[A-Za-z\s\-']+$")
RX_AR  = re.compile(r"^[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\s]+$")


def validate_national_id(value):
    if not value or not RX_NID.match(str(value)):
        raise serializers.ValidationError(
            "National ID must be exactly 10 digits."
        )
    return value


def validate_english_name(value):
    if not value or not RX_EN.match(value.strip()):
        raise serializers.ValidationError(
            "English name must contain only English letters, spaces, hyphens or apostrophes."
        )
    return value


def validate_arabic_name(value):
    if not value:
        return value  # Arabic name is optional on Patient
    if not RX_AR.match(value.strip()):
        raise serializers.ValidationError(
            "Arabic name must contain only Arabic characters."
        )
    return value


class MedicalHistoryEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = MedicalHistoryEntry
        fields = ("id", "kind", "title", "body", "recorded_at")


class PatientSerializer(serializers.ModelSerializer):
    history_count = serializers.SerializerMethodField()
    critical_notes_count = serializers.SerializerMethodField()
    pre_registered_donor_alert = serializers.SerializerMethodField()
    organs_pledged = serializers.SerializerMethodField()
    assigned_neurologist_1_name = serializers.CharField(
        source="assigned_neurologist_1.full_name", read_only=True
    )
    assigned_neurologist_2_name = serializers.CharField(
        source="assigned_neurologist_2.full_name", read_only=True
    )

    class Meta:
        model = Patient
        fields = (
            "id",
            "national_id",
            "full_name_en",
            "full_name_ar",
            "dob",
            "blood_type",
            "sex",
            "governorate",
            "donor_status",
            "is_pre_registered_donor",
            "pre_registration_qr_token",
            "pre_registered_donor_alert",
            "organs_pledged",
            "brain_death_assessment_locked",
            "assigned_neurologist_1",
            "assigned_neurologist_1_name",
            "assigned_neurologist_2",
            "assigned_neurologist_2_name",
            "urgency",
            "created_at",
            "history_count",
            "critical_notes_count",
        )
        read_only_fields = (
            "brain_death_assessment_locked",
            "assigned_neurologist_1",
            "assigned_neurologist_2",
            # donor_status tracks critical workflow milestones (brain death,
            # family consent, MoH approval, procurement).  Direct writes
            # through PatientViewSet bypass coordination workflow guards, so
            # only the coordination layer may advance this field via model-
            # level saves.  Clients that need to read current status still
            # receive the field; they simply cannot overwrite it here.
            "donor_status",
        )

    # ── Round 3 field validators ──────────────────────────────────────
    def validate_national_id(self, v):
        return validate_national_id(v)

    def validate_full_name_en(self, v):
        return validate_english_name(v)

    def validate_full_name_ar(self, v):
        return validate_arabic_name(v)

    def get_history_count(self, obj):
        return obj.history.count()

    def get_critical_notes_count(self, obj):
        return obj.clinical_notes.filter(is_critical=True).count()

    def get_pre_registered_donor_alert(self, obj):
        return bool(obj.is_pre_registered_donor)

    def get_organs_pledged(self, obj):
        if not obj.is_pre_registered_donor:
            return []
        try:
            from apps.portal.models import DonorRegistration
        except Exception:
            return []
        reg = (
            DonorRegistration.objects
            .filter(national_id=obj.national_id)
            .order_by("-id")
            .first()
        )
        if not reg:
            return []
        return getattr(reg, "organs_pledged", []) or []


# ── Patient portal (read-only) ────────────────────────────────────────────────

class HospitalSimpleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Hospital
        fields = ("id", "name_en", "name_ar", "governorate")


class PatientPortalSerializer(serializers.ModelSerializer):
    hospital = HospitalSimpleSerializer(read_only=True)

    class Meta:
        model = Patient
        fields = (
            "id", "national_id", "full_name_en", "full_name_ar",
            "dob", "blood_type", "sex", "governorate",
            "hospital", "created_at",
            # Patient-safe clinical summary (read-only). Operational / sensitive
            # fields (HLA typing, PRA, crossmatch, serology, neurologist
            # assignment, donor / brain-death workflow) deliberately stay
            # staff-only and are NOT exposed here.
            "primary_diagnosis", "secondary_diagnoses", "unos_status",
            "waiting_list_since", "gfr", "meld_score",
            "current_medications", "allergies", "referring_physician",
        )
        read_only_fields = fields


class ExtractedFieldPortalSerializer(serializers.ModelSerializer):
    document_kind = serializers.CharField(source="document.kind", read_only=True)
    document_date = serializers.DateTimeField(source="document.created_at", read_only=True)

    class Meta:
        model = ExtractedField
        fields = ("id", "field_key", "field_value", "confidence", "document_kind", "document_date")


class RelativeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Relative
        fields = ("id", "full_name", "relationship", "phone", "national_id", "notes")


CLINICAL_NOTE_BODY_MAX_LENGTH = 20_000


class ClinicalNoteSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.full_name", read_only=True)
    author_role = serializers.CharField(source="author.role", read_only=True)
    body = serializers.CharField(max_length=CLINICAL_NOTE_BODY_MAX_LENGTH)

    class Meta:
        model = ClinicalNote
        fields = (
            "id", "patient", "kind", "body", "is_critical",
            "author", "author_name", "author_role",
            "created_at", "updated_at",
        )
        read_only_fields = ("author", "author_name", "author_role", "patient", "created_at", "updated_at")

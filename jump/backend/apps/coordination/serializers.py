from rest_framework import serializers
from .models import (
    Donor,
    WaitingListEntry,
    Match,
    FamilyConsentPackage,
    TransplantReadinessScore,
)
from apps.patients.serializers import PatientSerializer


class DonorSerializer(serializers.ModelSerializer):
    patient = PatientSerializer(read_only=True)
    patient_id = serializers.IntegerField(write_only=True, required=False, allow_null=True)
    registering_hospital = serializers.PrimaryKeyRelatedField(read_only=True)
    registering_hospital_name = serializers.CharField(source="registering_hospital.name_en", read_only=True)

    class Meta:
        model = Donor
        fields = (
            "id",
            "kind",
            "status",
            "patient",
            "patient_id",
            "organs_pledged",
            "registered_at",
            "registering_hospital",
            "registering_hospital_name",
            "notes",
        )


class WaitingListEntrySerializer(serializers.ModelSerializer):
    recipient = PatientSerializer(source="recipient_patient", read_only=True)
    hospital_name = serializers.CharField(source="hospital.name_en", read_only=True)

    class Meta:
        model = WaitingListEntry
        fields = (
            "id",
            "recipient",
            "recipient_patient",
            "organ_needed",
            "urgency",
            "hla_profile",
            "listed_at",
            "hospital",
            "hospital_name",
        )


class FamilyConsentPackageSerializer(serializers.ModelSerializer):
    class Meta:
        model = FamilyConsentPackage
        fields = ("id", "donor", "package_text", "fatwa_refs", "generated_at")


class ReadinessSerializer(serializers.ModelSerializer):
    score = serializers.IntegerField(read_only=True)

    class Meta:
        model = TransplantReadinessScore
        fields = (
            "id",
            "match",
            "blood_supply_ok",
            "icu_bed_ok",
            "surgical_team_ok",
            "recipient_prepped_ok",
            "computed_at",
            "score",
        )


class MatchSerializer(serializers.ModelSerializer):
    donor = DonorSerializer(read_only=True)
    waiting_list_entry = WaitingListEntrySerializer(read_only=True)
    readiness = ReadinessSerializer(read_only=True)

    class Meta:
        model = Match
        fields = (
            "id",
            "donor",
            "waiting_list_entry",
            "organ",
            "compatibility_score",
            "cold_ischemia_window_seconds",
            "time_remaining_seconds",
            "status",
            "created_at",
            "approved_by_moh",
            "readiness",
        )

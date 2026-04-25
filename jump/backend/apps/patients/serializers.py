from rest_framework import serializers
from .models import Patient, MedicalHistoryEntry


class MedicalHistoryEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = MedicalHistoryEntry
        fields = ("id", "kind", "title", "body", "recorded_at")


class PatientSerializer(serializers.ModelSerializer):
    history_count = serializers.SerializerMethodField()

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
            "created_at",
            "history_count",
        )

    def get_history_count(self, obj):
        return obj.history.count()

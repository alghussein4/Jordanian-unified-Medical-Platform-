from rest_framework import serializers

from .models import MedicalHistoryEntry, Patient


class MedicalHistoryEntrySerializer(serializers.ModelSerializer):
    class Meta:
        model = MedicalHistoryEntry
        fields = ("id", "kind", "title", "body", "recorded_at")


class PatientSerializer(serializers.ModelSerializer):
    history_count = serializers.SerializerMethodField()
    # Round 2: surface donor-pathway flags + the pre-registered alert payload
    # so the frontend can render a green banner without a second round trip.
    pre_registered_donor_alert = serializers.SerializerMethodField()
    organs_pledged = serializers.SerializerMethodField()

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
            "created_at",
            "history_count",
        )

    def get_history_count(self, obj):
        return obj.history.count()

    def get_pre_registered_donor_alert(self, obj):
        return bool(obj.is_pre_registered_donor)

    def get_organs_pledged(self, obj):
        if not obj.is_pre_registered_donor:
            return []
        # Look up the matching public-portal donor registration by national_id.
        # Imported lazily to avoid an app-loading cycle.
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

from rest_framework import serializers
from .models import (
    Governorate,
    HospitalReadinessSnapshot,
    OrganUtilizationStat,
    WaitingListMortality,
    OutbreakAlert,
)


class GovernorateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Governorate
        fields = ("id", "name_en", "name_ar", "geojson", "centroid_lat", "centroid_lng")


class HospitalReadinessSerializer(serializers.ModelSerializer):
    hospital_name = serializers.CharField(source="hospital.name_en", read_only=True)
    governorate = serializers.CharField(source="hospital.governorate", read_only=True)
    is_transplant_authorized = serializers.BooleanField(source="hospital.is_transplant_authorized", read_only=True)

    class Meta:
        model = HospitalReadinessSnapshot
        fields = (
            "id",
            "hospital",
            "hospital_name",
            "governorate",
            "is_transplant_authorized",
            "icu_beds_available",
            "surgical_team_available",
            "blood_supply",
            "captured_at",
        )


class OrganUtilizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrganUtilizationStat
        fields = "__all__"


class WaitingListMortalitySerializer(serializers.ModelSerializer):
    class Meta:
        model = WaitingListMortality
        fields = "__all__"


class OutbreakAlertSerializer(serializers.ModelSerializer):
    governorate_name = serializers.CharField(source="governorate.name_en", read_only=True)

    class Meta:
        model = OutbreakAlert
        fields = (
            "id",
            "governorate",
            "governorate_name",
            "disease",
            "severity",
            "started_at",
            "ended_at",
            "transplant_relevance_note",
        )

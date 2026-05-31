from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .models import Hospital, MohHospitalAssignment, User


class HospitalSerializer(serializers.ModelSerializer):
    class Meta:
        model = Hospital
        fields = (
            "id",
            "name_en",
            "name_ar",
            "governorate",
            "city",
            "sector",
            "is_transplant_authorized",
            "organs_authorized",
            "heart_program_active",
            "needs_verification",
            "lat",
            "lng",
        )


class UserSerializer(serializers.ModelSerializer):
    hospital = HospitalSerializer(read_only=True)

    class Meta:
        model = User
        fields = ("id", "email", "username", "full_name", "role", "hospital", "moh_id", "created_at")


class JumpTokenObtainPairSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["role"] = user.role
        token["full_name"] = user.full_name
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        data["user"] = UserSerializer(self.user).data
        return data

    # TokenObtainPairSerializer is a Serializer (not ModelSerializer), so the
    # base abstract create/update have no meaningful default. Provide stubs to
    # satisfy abstract-method without changing behavior — login never calls
    # them (it goes through validate()).
    def create(self, validated_data):
        raise NotImplementedError("Token serializer does not support create().")

    def update(self, instance, validated_data):
        raise NotImplementedError("Token serializer does not support update().")


class MohHospitalAssignmentSerializer(serializers.ModelSerializer):
    moh_user_email = serializers.CharField(source="moh_user.email", read_only=True)
    moh_user_full_name = serializers.CharField(source="moh_user.full_name", read_only=True)
    hospital_name_en = serializers.CharField(source="hospital.name_en", read_only=True)
    hospital_name_ar = serializers.CharField(source="hospital.name_ar", read_only=True)
    hospital_governorate = serializers.CharField(source="hospital.governorate", read_only=True)

    class Meta:
        model = MohHospitalAssignment
        fields = (
            "id",
            "moh_user",
            "moh_user_email",
            "moh_user_full_name",
            "hospital",
            "hospital_name_en",
            "hospital_name_ar",
            "hospital_governorate",
            "is_primary",
            "assigned_at",
        )

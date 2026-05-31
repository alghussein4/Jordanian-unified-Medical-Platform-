import secrets
import string

from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .models import HOSPITAL_STAFF_ROLES, Hospital, MohHospitalAssignment, ROLE_CHOICES, User


def _generate_password(length: int = 14) -> str:
    alphabet = string.ascii_letters + string.digits + "!@#%&*+-?"
    return "".join(secrets.choice(alphabet) for _ in range(length))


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


class SignupSerializer(serializers.ModelSerializer):
    """Public account self-registration (/api/v1/auth/signup).

    Distinct from the public donor-pledge portal (/portal/register) and from
    MoH-only provisioning (/auth/register/). Anyone may create a PATIENT or a
    hospital-staff account; MoH accounts cannot be self-created. A generated
    username and login credentials are emailed to the registrant.
    """

    password = serializers.CharField(
        write_only=True, required=False, allow_blank=True, min_length=10
    )
    hospital_id = serializers.PrimaryKeyRelatedField(
        queryset=Hospital.objects.all(),
        source="hospital",
        required=False,
        allow_null=True,
    )

    class Meta:
        model = User
        fields = ("email", "full_name", "role", "hospital_id", "password")

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate_role(self, value):
        valid = {choice for choice, _ in ROLE_CHOICES}
        if value not in valid:
            raise serializers.ValidationError(f"Role must be one of {sorted(valid)}.")
        if value == "MOH":
            raise serializers.ValidationError(
                "Ministry of Health accounts cannot be self-registered."
            )
        return value

    def validate(self, attrs):
        role = attrs.get("role")
        hospital = attrs.get("hospital")
        if role in HOSPITAL_STAFF_ROLES and not hospital:
            raise serializers.ValidationError(
                {"hospital_id": "Hospital is required for hospital-staff accounts."}
            )
        password = attrs.get("password")
        if password:
            validate_password(password)
        return attrs

    def create(self, validated_data):
        raw_password = validated_data.pop("password", "") or _generate_password()
        user = User(**validated_data)
        # Self-registered hospital-staff accounts must be approved/activated by
        # an administrator before they can authenticate — otherwise anyone could
        # anonymously provision an active clinical account at any hospital and
        # read hospital-scoped patient data. Patient accounts activate normally.
        if user.role in HOSPITAL_STAFF_ROLES:
            user.is_active = False
        user.set_password(raw_password)
        user.save()
        # Expose the effective password to the view so it can be emailed.
        self._raw_password = raw_password
        # Flag for the view so it can tailor the response / messaging.
        self._pending_activation = not user.is_active
        return user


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

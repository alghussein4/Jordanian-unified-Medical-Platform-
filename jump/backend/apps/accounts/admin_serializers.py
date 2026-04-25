import secrets
import string

from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .models import Hospital, ROLE_CHOICES, User
from .serializers import HospitalSerializer


def _generate_password(length: int = 14) -> str:
    """Random URL-safe password the MOH coordinator can hand to the new user."""
    alphabet = string.ascii_letters + string.digits + "!@#%&*+-?"
    return "".join(secrets.choice(alphabet) for _ in range(length))


class UserAdminListSerializer(serializers.ModelSerializer):
    hospital = HospitalSerializer(read_only=True)

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "full_name",
            "role",
            "hospital",
            "moh_id",
            "is_active",
            "created_at",
        )


class UserAdminCreateSerializer(serializers.ModelSerializer):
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
        fields = (
            "email",
            "full_name",
            "role",
            "hospital_id",
            "moh_id",
            "password",
        )

    def validate_role(self, value):
        valid = {choice for choice, _ in ROLE_CHOICES}
        if value not in valid:
            raise serializers.ValidationError(f"Role must be one of {sorted(valid)}.")
        if value == "PATIENT":
            # Patients use the public donor portal flow, not this admin endpoint.
            raise serializers.ValidationError(
                "PATIENT accounts are created via the public portal, not the admin panel."
            )
        return value

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate(self, attrs):
        role = attrs.get("role")
        hospital = attrs.get("hospital")
        if role in ("DOCTOR", "LAB_TECH") and not hospital:
            raise serializers.ValidationError(
                {"hospital_id": "Hospital is required for DOCTOR and LAB_TECH accounts."}
            )
        password = attrs.get("password")
        if password:
            # Run Django's standard password validators when a password is supplied.
            validate_password(password)
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password", "") or _generate_password()
        generated = "password" not in self.initial_data or not self.initial_data.get("password")
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user, (password if generated else None)


class UserAdminUpdateSerializer(serializers.ModelSerializer):
    hospital_id = serializers.PrimaryKeyRelatedField(
        queryset=Hospital.objects.all(),
        source="hospital",
        required=False,
        allow_null=True,
    )

    class Meta:
        model = User
        fields = ("full_name", "role", "hospital_id", "moh_id", "is_active")

    def validate_role(self, value):
        valid = {choice for choice, _ in ROLE_CHOICES}
        if value not in valid:
            raise serializers.ValidationError(f"Role must be one of {sorted(valid)}.")
        return value

    def validate(self, attrs):
        # Determine effective role + hospital for the cross-field rule.
        role = attrs.get("role", self.instance.role if self.instance else None)
        if "hospital" in attrs:
            hospital = attrs["hospital"]
        else:
            hospital = self.instance.hospital if self.instance else None
        if role in ("DOCTOR", "LAB_TECH") and not hospital:
            raise serializers.ValidationError(
                {"hospital_id": "Hospital is required for DOCTOR and LAB_TECH accounts."}
            )
        return attrs

from rest_framework import serializers
from .models import DonorRegistration, PortalFAQ


class DonorRegistrationSerializer(serializers.ModelSerializer):
    """Internal serializer used on POST /portal/register only.

    Returns the data the registrant just submitted plus their qr_token so
    they can save / share the donor card link. Never returned by the public
    GET /portal/card/<qr_token> endpoint — that uses DonorCardSerializer.
    """

    class Meta:
        model = DonorRegistration
        fields = (
            "id",
            "national_id",
            "full_name",
            "email",
            "dob",
            "organs_pledged",
            "signed_at",
            "qr_token",
            "family_notified",
            "family_email",
        )
        read_only_fields = ("signed_at", "qr_token")


class DonorCardSerializer(serializers.ModelSerializer):
    """Public donor-card payload — minimised to non-sensitive fields.

    The QR token in a wallet/lock-screen photo is enough to look up a card,
    so we deliberately do NOT echo back national_id, email, family_email,
    or dob. We expose only what a paramedic on scene needs: the donor's
    name, the organs they pledged, and proof the registration is genuine.
    """

    national_id_masked = serializers.SerializerMethodField()

    class Meta:
        model = DonorRegistration
        fields = (
            "id",
            "full_name",
            "national_id_masked",
            "organs_pledged",
            "signed_at",
            "qr_token",
        )
        read_only_fields = fields

    def get_national_id_masked(self, obj):
        nid = (obj.national_id or "").strip()
        if len(nid) <= 4:
            return "•" * len(nid)
        return "•" * (len(nid) - 4) + nid[-4:]


class PortalFAQSerializer(serializers.ModelSerializer):
    class Meta:
        model = PortalFAQ
        fields = ("id", "question_en", "question_ar", "answer_en", "answer_ar", "category")

from rest_framework import serializers


class UltrasoundUploadSerializer(serializers.Serializer):
    image = serializers.ImageField()
    organ_type = serializers.ChoiceField(
        choices=["kidney", "liver", "general"], default="general"
    )
    # Free-text patient name (label only — not a DB reference, so no scoping risk).
    patient_name = serializers.CharField(required=False, allow_blank=True, max_length=200)

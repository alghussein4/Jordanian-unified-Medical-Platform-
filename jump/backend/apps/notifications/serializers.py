from rest_framework import serializers

from .models import NotificationLog


class NotificationLogSerializer(serializers.ModelSerializer):
    trigger_event_label = serializers.CharField(
        source="get_trigger_event_display", read_only=True
    )
    is_read = serializers.SerializerMethodField()
    deep_link = serializers.SerializerMethodField()

    class Meta:
        model = NotificationLog
        fields = (
            "id",
            "trigger_event",
            "trigger_event_label",
            "case_id",
            "case_type",
            "subject",
            "body_text",
            "sent_at",
            "status",
            "is_read",
            "deep_link",
        )

    def get_is_read(self, obj):
        return obj.status == "read"

    def get_deep_link(self, obj):
        if obj.case_id is None:
            return ""
        # Frontend handles routing; we just hint the case path.
        return f"/app/cases/{obj.case_id}"

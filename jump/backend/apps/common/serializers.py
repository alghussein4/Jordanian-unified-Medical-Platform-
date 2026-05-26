from rest_framework import serializers
from .models import AuditEntry


class AuditEntrySerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source="actor_user.full_name", read_only=True)
    actor_role = serializers.CharField(source="actor_user.role", read_only=True)
    actor_email = serializers.CharField(source="actor_user.email", read_only=True)

    class Meta:
        model = AuditEntry
        fields = (
            "id", "action", "entity_type", "entity_id",
            "before", "after", "occurred_at", "ip",
            "actor_name", "actor_role", "actor_email",
        )

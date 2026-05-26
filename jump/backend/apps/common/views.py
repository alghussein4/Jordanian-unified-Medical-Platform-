from rest_framework import generics
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated

from .models import AuditEntry
from .serializers import AuditEntrySerializer

HISTORY_ALLOWED_ROLES = {"MOH", "DOCTOR", "HOSPITAL_COORDINATOR"}


class AuditHistoryView(generics.ListAPIView):
    """
    GET /api/v1/history/
    Returns audit log entries. MOH sees all; hospital staff see entries
    originating from their hospital only.

    Query params:
      entity_type  — filter by entity type (e.g. ClinicalNote, Patient)
      entity_id    — filter by entity primary key
      action       — filter by action substring (e.g. note, portal)
    """
    serializer_class = AuditEntrySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.role not in HISTORY_ALLOWED_ROLES:
            raise PermissionDenied("Access restricted to medical coordinators and doctors.")

        qs = AuditEntry.objects.select_related("actor_user")

        entity_type = self.request.query_params.get("entity_type")
        entity_id = self.request.query_params.get("entity_id")
        action = self.request.query_params.get("action")

        if entity_type:
            qs = qs.filter(entity_type=entity_type)
        if entity_id:
            qs = qs.filter(entity_id=str(entity_id))
        if action:
            qs = qs.filter(action__icontains=action)

        if user.role != "MOH":
            qs = qs.filter(actor_user__hospital=user.hospital)

        return qs[:300]

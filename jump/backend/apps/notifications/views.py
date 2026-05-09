from rest_framework import generics
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import NotificationLog
from .serializers import NotificationLogSerializer


class NotificationListView(generics.ListAPIView):
    """Last 20 notifications for the current user, newest first."""

    serializer_class = NotificationLogSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            NotificationLog.objects
            .filter(recipient_user=self.request.user)
            .order_by("-sent_at")[:20]
        )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def unread_count(request):
    n = NotificationLog.objects.filter(
        recipient_user=request.user
    ).exclude(status="read").count()
    return Response({"unread": n})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def mark_read(request, pk):
    try:
        log = NotificationLog.objects.get(pk=pk, recipient_user=request.user)
    except NotificationLog.DoesNotExist:
        return Response({"detail": "not found"}, status=404)
    if log.status != "read":
        log.status = "read"
        log.save(update_fields=["status"])
    return Response(NotificationLogSerializer(log).data)

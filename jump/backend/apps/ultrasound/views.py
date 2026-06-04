import base64
import logging

from django.core.cache import cache
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .echocare import device_str, weights_available
from .serializers import UltrasoundUploadSerializer
from .tasks import segment_task

logger = logging.getLogger(__name__)

MODEL_NAME = "MedSAM (ViT-B)"

# How long the task-owner mapping is retained for poll-time scoping. Polling
# lasts at most a few minutes, so an hour is generous.
_OWNER_TTL = 60 * 60


def _owner_key(task_id):
    return f"ultrasound_owner:{task_id}"


class IsMohOrHospitalStaff(IsAuthenticated):
    """MOH or any hospital staff role — patients are excluded.

    Mirrors apps.records so newly added staff roles are honored automatically via
    apps.accounts.models.HOSPITAL_STAFF_ROLES.
    """

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        from apps.common.permissions import IsHospitalStaff, IsMoh

        return IsMoh().has_permission(request, view) or IsHospitalStaff().has_permission(
            request, view
        )


class UltrasoundSegmentView(APIView):
    """Enqueue a segmentation job and return its task id.

    MedSAM (ViT-B) inference is CPU-heavy and can take minutes without a GPU, so
    we run it in a Celery worker instead of holding the HTTP request open. The
    client polls :class:`UltrasoundResultView` for the result.
    """

    permission_classes = [IsMohOrHospitalStaff]
    parser_classes = [MultiPartParser, FormParser]
    # Cap submissions well below the generic user rate so a single staff account
    # cannot flood the worker with expensive jobs.
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "ultrasound_segment"

    def post(self, request):
        s = UltrasoundUploadSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=status.HTTP_400_BAD_REQUEST)

        image_b64 = base64.b64encode(s.validated_data["image"].read()).decode()
        async_result = segment_task.delay(
            image_b64,
            s.validated_data.get("organ_type", "general"),
            s.validated_data.get("patient_name", ""),
            request.user.id,
        )
        # Record the owner so the result endpoint can scope reads in every task
        # state, not just on success.
        cache.set(_owner_key(async_result.id), request.user.id, _OWNER_TTL)
        return Response(
            {"task_id": async_result.id, "status": "queued"},
            status=status.HTTP_202_ACCEPTED,
        )


class UltrasoundResultView(APIView):
    """Poll for the result of a segmentation job.

    Scoped to the submitting user: the task records the owner id and we 404 for
    anyone else, so one staff account cannot read another's job result. Uses the
    default user throttle (generous) so polling is not rate-limited.
    """

    permission_classes = [IsMohOrHospitalStaff]

    def get(self, request, task_id):
        from celery.result import AsyncResult

        from jump.celery import app as celery_app

        owner = cache.get(_owner_key(task_id))
        if owner is not None and owner != request.user.id:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)

        res = AsyncResult(task_id, app=celery_app)
        state = res.state

        if state == "FAILURE":
            logger.error("Ultrasound task %s failed", task_id)
            return Response({"status": "error", "error": "Segmentation failed."})

        if state != "SUCCESS":
            # PENDING / STARTED / unknown id all surface as "still working".
            return Response({"status": "processing", "state": state})

        data = dict(res.result or {})
        if data.pop("_owner_id", None) != request.user.id:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(data)


class UltrasoundHealthView(APIView):
    permission_classes = [IsMohOrHospitalStaff]

    def get(self, request):
        present = weights_available()
        return Response(
            {
                "status": "ready" if present else "model_not_loaded",
                "weights_present": present,
                "device": device_str(),
                "model": MODEL_NAME,
            }
        )

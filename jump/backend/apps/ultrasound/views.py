import logging

from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .echocare import (
    ModelNotLoaded,
    device_str,
    run_segmentation,
    weights_available,
)
from .serializers import UltrasoundUploadSerializer

logger = logging.getLogger(__name__)

MODEL_NAME = "EchoCare (SwinUNETR)"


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
    permission_classes = [IsMohOrHospitalStaff]
    parser_classes = [MultiPartParser, FormParser]
    # On-device SwinUNETR inference is CPU-heavy; cap it well below the generic
    # user rate so a single staff account cannot flood the worker.
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "ultrasound_segment"

    def post(self, request):
        s = UltrasoundUploadSerializer(data=request.data)
        if not s.is_valid():
            return Response(s.errors, status=status.HTTP_400_BAD_REQUEST)

        try:
            result = run_segmentation(s.validated_data["image"].read())
        except ModelNotLoaded as e:
            # Not an error — the feature is built but no checkpoint is installed
            # yet. We never fabricate output, so report a clear state instead.
            return Response(
                {
                    "status": "model_not_loaded",
                    "message": str(e),
                    "model": MODEL_NAME,
                    "device": device_str(),
                }
            )
        except Exception as e:  # noqa: BLE001
            logger.error("Ultrasound segmentation error: %s", e, exc_info=True)
            return Response(
                {"status": "error", "error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        result["organ_type"] = s.validated_data.get("organ_type", "general")
        result["patient_name"] = s.validated_data.get("patient_name", "")
        return Response(result)


class UltrasoundHealthView(APIView):
    permission_classes = [IsMohOrHospitalStaff]

    def get(self, request):
        return Response(
            {
                "status": "ready" if weights_available() else "model_not_loaded",
                "weights_present": weights_available(),
                "device": device_str(),
                "model": MODEL_NAME,
            }
        )

from rest_framework import viewsets, mixins, generics
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied

from .models import Patient, MedicalHistoryEntry
from .serializers import PatientSerializer, MedicalHistoryEntrySerializer
from apps.common.permissions import IsMoh, IsHospitalStaff


class IsMohOrHospitalStaff(IsAuthenticated):
    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return getattr(request.user, "role", None) in ("MOH", "DOCTOR", "LAB_TECH")


class PatientViewSet(viewsets.ModelViewSet):
    serializer_class = PatientSerializer
    permission_classes = [IsMohOrHospitalStaff]

    def get_queryset(self):
        user = self.request.user
        if user.role == "MOH":
            return Patient.objects.all()
        if user.hospital_id:
            return Patient.objects.filter(hospital=user.hospital)
        return Patient.objects.none()

    def _assert_same_hospital(self, patient):
        user = self.request.user
        if user.role == "MOH":
            return
        if patient.hospital_id != user.hospital_id:
            raise PermissionDenied("You do not have access to this patient.")

    def perform_create(self, serializer):
        user = self.request.user
        hospital = user.hospital if user.is_authenticated else None
        serializer.save(
            registered_by=user if user.is_authenticated else None,
            hospital=hospital,
        )

    def update(self, request, *args, **kwargs):
        patient = self.get_object()
        self._assert_same_hospital(patient)
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        patient = self.get_object()
        self._assert_same_hospital(patient)
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=["get"], url_path="history")
    def history(self, request, pk=None):
        patient = self.get_object()
        self._assert_same_hospital(patient)
        entries = MedicalHistoryEntry.objects.filter(patient=patient)
        return Response(MedicalHistoryEntrySerializer(entries, many=True).data)

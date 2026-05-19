from rest_framework import viewsets, generics
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied, NotFound

from apps.common.permissions import IsMoh, IsHospitalStaff, IsPatient
from apps.records.models import ExtractedField
from .models import Patient, MedicalHistoryEntry, Relative
from .serializers import (
    PatientSerializer,
    MedicalHistoryEntrySerializer,
    PatientPortalSerializer,
    ExtractedFieldPortalSerializer,
    RelativeSerializer,
    HospitalSimpleSerializer,
)


class IsMohOrHospitalStaff(IsAuthenticated):
    """MOH or any hospital staff role.

    Delegates the hospital-staff role set to ``IsHospitalStaff`` so that newly
    added staff roles (NURSE, RADIOLOGIST, NEUROLOGIST, HOSPITAL_COORDINATOR,
    etc.) are honored automatically without editing this class.
    """

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return IsMoh().has_permission(request, view) or IsHospitalStaff().has_permission(request, view)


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
    def history(self, request, pk=None):  # pylint: disable=unused-argument
        patient = self.get_object()
        self._assert_same_hospital(patient)
        entries = MedicalHistoryEntry.objects.filter(patient=patient)
        return Response(MedicalHistoryEntrySerializer(entries, many=True).data)


# ── Patient portal views (PATIENT role, read-only) ────────────────────────────

class _PatientPortalBase(generics.GenericAPIView):
    permission_classes = [IsPatient]

    def _get_patient(self):
        try:
            return self.request.user.patient_record
        except Patient.DoesNotExist as exc:
            raise NotFound("No medical record is linked to this account yet.") from exc


class MyProfileView(_PatientPortalBase, generics.RetrieveAPIView):
    serializer_class = PatientPortalSerializer

    def get_object(self):
        return self._get_patient()


class MyHistoryView(_PatientPortalBase, generics.ListAPIView):
    serializer_class = MedicalHistoryEntrySerializer

    def get_queryset(self):
        return MedicalHistoryEntry.objects.filter(patient=self._get_patient())


class MyLabsView(_PatientPortalBase, generics.ListAPIView):
    serializer_class = MedicalHistoryEntrySerializer

    def get_queryset(self):
        return MedicalHistoryEntry.objects.filter(patient=self._get_patient(), kind="lab_result")


# Keys that the current OCR pipeline (MOCK_FIELDS in records/views.py) emits.
# Forward-compat keys kept for when real OCR integration is wired in.
VITAL_FIELD_KEYS = {
    # ── Produced today by the mock OCR pipeline ───────────────────────────
    "hemoglobin_g_dl",
    "creatinine_mg_dl",
    "alt_iu_l",
    "bilirubin_mg_dl",
    "ejection_fraction_pct",
    "sodium_meq_l",
    # ── Forward-compat: expected from a real OCR / structured lab feed ────
    "blood_pressure", "systolic_bp", "diastolic_bp",
    "heart_rate", "pulse", "respiratory_rate",
    "temperature", "body_temperature",
    "oxygen_saturation", "spo2",
    "weight", "height", "bmi",
    "blood_glucose", "fasting_glucose",
}


class MyVitalsView(_PatientPortalBase, generics.ListAPIView):
    serializer_class = ExtractedFieldPortalSerializer

    def get_queryset(self):
        return ExtractedField.objects.filter(
            document__patient=self._get_patient(),
            field_key__in=VITAL_FIELD_KEYS,
        ).select_related("document")


class MyHospitalsView(_PatientPortalBase):

    def get(self, request, *args, **kwargs):
        patient = self._get_patient()
        hospitals = {}
        if patient.hospital:
            hospitals[patient.hospital.pk] = patient.hospital
        entries = (
            MedicalHistoryEntry.objects
            .filter(patient=patient)
            .select_related("recorded_by__hospital")
        )
        for entry in entries:
            if entry.recorded_by and entry.recorded_by.hospital:
                h = entry.recorded_by.hospital
                hospitals[h.pk] = h
        return Response(HospitalSimpleSerializer(list(hospitals.values()), many=True).data)


class MyRelativesView(_PatientPortalBase, generics.ListAPIView):
    serializer_class = RelativeSerializer

    def get_queryset(self):
        return Relative.objects.filter(patient=self._get_patient())

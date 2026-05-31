from django.db import transaction
from rest_framework import viewsets, generics
from rest_framework.decorators import action
from rest_framework.generics import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied, NotFound

from apps.common.permissions import IsMoh, IsHospitalStaff, IsPatient
from apps.common.audit import record
from apps.records.models import ExtractedField
from .models import ClinicalNote, Patient, MedicalHistoryEntry, Relative, TransplantProfile
from .organ_health_scoring import score_graft
from .serializers import (
    ClinicalNoteSerializer,
    PatientSerializer,
    MedicalHistoryEntrySerializer,
    PatientPortalSerializer,
    ExtractedFieldPortalSerializer,
    RelativeSerializer,
    HospitalSimpleSerializer,
)

NOTES_WRITER_ROLES = {
    "DOCTOR", "NURSE", "RADIOLOGIST", "NEUROLOGIST", "HOSPITAL_COORDINATOR", "MOH",
}

# Only clinical/coordination roles may change triage urgency. Lab techs,
# radiologists, neurologists do NOT set triage priority (they can write notes
# / report findings, but the urgency flag drives the critical-alert banner
# and case prioritisation, so it stays with bedside clinicians + coordinators).
URGENCY_WRITER_ROLES = {"DOCTOR", "NURSE", "HOSPITAL_COORDINATOR", "MOH"}

# Note kinds that are clinician-internal and must NOT be surfaced to the
# patient themselves via the patient-portal view of their own notes.
PATIENT_HIDDEN_NOTE_KINDS = {"critical_alert"}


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
        # Triage urgency drives the critical-alert banner; only bedside
        # clinicians and coordinators (not lab techs / radiologists /
        # neurologists) may change it. Audit every actual change.
        #
        # Wrap the read-old / save / audit-write sequence in a single atomic
        # block with a row-level lock on the patient. Under heavy concurrent
        # edits to the same patient this prevents the audit row's "before"
        # value from drifting away from what was actually overwritten by a
        # racing request — readers serialize on the locked row, so each
        # writer sees a consistent old→new pair and commits both rows
        # together (or rolls both back).
        if (
            "urgency" in request.data
            and request.user.role not in URGENCY_WRITER_ROLES
        ):
            raise PermissionDenied(
                "Your role is not permitted to change patient urgency."
            )
        # donor_status encodes critical coordination milestones (brain death,
        # family consent, MoH approval, procurement).  Accepting direct writes
        # here would let any hospital-staff role bypass the coordination
        # workflow entirely.  All donor_status transitions must go through the
        # dedicated coordination endpoints.
        if "donor_status" in request.data:
            raise PermissionDenied(
                "donor_status cannot be changed through the patient update endpoint. "
                "Use the coordination workflow endpoints."
            )
        with transaction.atomic():
            locked = Patient.objects.select_for_update().get(pk=patient.pk)
            old_urgency = locked.urgency
            wants_urgency_change = (
                "urgency" in request.data
                and request.data.get("urgency") != old_urgency
            )
            response = super().update(request, *args, **kwargs)
            if wants_urgency_change:
                new_urgency = (
                    Patient.objects.filter(pk=patient.pk)
                    .values_list("urgency", flat=True)
                    .first()
                )
                if new_urgency != old_urgency:
                    record(
                        request, "patient.urgency.update", "patient", patient.id,
                        before={"urgency": old_urgency},
                        after={"urgency": new_urgency},
                    )
        return response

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

    @action(detail=True, methods=["get"], url_path="graft-health")
    def graft_health(self, request, pk=None):  # pylint: disable=unused-argument
        """Compute the graft-health score for a transplant recipient.

        Returns 404 with a `has_profile: false` marker when the patient has no
        TransplantProfile, so the UI can render an empty-state instead of an
        error.
        """
        patient = self.get_object()
        self._assert_same_hospital(patient)
        profile = TransplantProfile.objects.filter(patient=patient).first()
        if not profile:
            return Response(
                {"has_profile": False,
                 "detail": "This patient has no transplant record."},
                status=404,
            )
        report = score_graft(profile)
        report["has_profile"] = True
        return Response(report)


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


# ── Clinical Notes ────────────────────────────────────────────────────────────

class ClinicalNoteListCreateView(generics.ListCreateAPIView):
    serializer_class = ClinicalNoteSerializer
    permission_classes = [IsAuthenticated]

    def _get_patient(self):
        user = self.request.user
        patient = get_object_or_404(Patient, pk=self.kwargs["patient_pk"])
        if user.role == "PATIENT":
            own = getattr(user, "patient_record", None)
            if not own or own.id != patient.id:
                raise PermissionDenied("You can only view your own notes.")
        elif user.role != "MOH":
            if patient.hospital_id != user.hospital_id:
                raise PermissionDenied("Access denied.")
        return patient

    def get_queryset(self):
        qs = ClinicalNote.objects.filter(patient=self._get_patient()).select_related("author")
        # Hide clinician-internal note kinds (critical_alert) from the patient
        # themselves — they're meant for internal escalation, not direct
        # disclosure. Hospital staff and MOH continue to see all notes.
        if self.request.user.role == "PATIENT":
            qs = qs.exclude(kind__in=PATIENT_HIDDEN_NOTE_KINDS)
        return qs

    def perform_create(self, serializer):
        user = self.request.user
        if user.role not in NOTES_WRITER_ROLES:
            raise PermissionDenied("Only medical staff can create notes.")
        patient = self._get_patient()
        # Wrap save + audit in one atomic block so the audit row can't drift
        # from the stored note under heavy concurrent edits.
        with transaction.atomic():
            note = serializer.save(patient=patient, author=user)
            record(
                self.request, "note.create", "ClinicalNote", note.id,
                after={"kind": note.kind, "is_critical": note.is_critical, "patient_id": patient.id},
            )

import time
from django.utils import timezone
from rest_framework import viewsets, status, generics
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Document, ExtractedField, ImagingFinding, OrganViabilityAssessment
from .serializers import DocumentSerializer, OrganViabilityAssessmentSerializer
from apps.patients.models import Patient


# Canned data so the demo lands well.
MOCK_FIELDS = [
    ("patient_name", "Yousef Al-Khatib", 0.97),
    ("national_id", "9871234567", 0.99),
    ("date_of_birth", "1981-03-14", 0.94),
    ("blood_type", "O+", 0.98),
    ("primary_diagnosis", "Cerebrovascular accident — brainstem haemorrhage", 0.91),
    ("admission_date", "2026-04-22", 0.93),
    ("hemoglobin_g_dl", "12.4", 0.96),
    ("creatinine_mg_dl", "0.9", 0.95),
    ("alt_iu_l", "28", 0.92),
    ("bilirubin_mg_dl", "0.8", 0.92),
    ("ejection_fraction_pct", "58", 0.90),
    ("sodium_meq_l", "138", 0.94),
]

MOCK_FINDINGS = [
    ("Brainstem haemorrhage", "Acute haemorrhage at the pontine level, consistent with brain death criteria.", "critical", 0.93),
    ("Heart morphology normal", "No structural defects observed; ventricular function preserved.", "info", 0.91),
    ("Both kidneys preserved", "No cysts, masses or hydronephrosis. Cortex thickness normal.", "info", 0.95),
    ("Mild hepatic steatosis", "Diffuse increased echogenicity, grade 1.", "warning", 0.84),
]

MOCK_VIABILITY = [
    ("heart",   "suitable",     "EF 58%, no structural defects, age 44, no inotropes >24h.", 0.92),
    ("liver",   "caution",      "Mild grade-1 steatosis; consider biopsy before transplant.",   0.78),
    ("kidney",  "suitable",     "Creatinine 0.9, normal cortex, no proteinuria reported.",      0.95),
    ("lungs",   "not_suitable", "PaO2/FiO2 ratio < 200, recent aspiration episode.",            0.88),
    ("pancreas","caution",      "BMI borderline, fasting glucose elevated on admission.",       0.71),
    ("cornea",  "suitable",     "No corneal pathology, donor non-septic.",                      0.96),
]


class IsMohOrHospitalStaff(IsAuthenticated):
    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return getattr(request.user, "role", None) in ("MOH", "DOCTOR", "LAB_TECH")


def _scoped_patient(user, patient_id):
    """Return the Patient if it is accessible by user, else None."""
    qs = Patient.objects.filter(id=patient_id)
    if user.role != "MOH":
        if not user.hospital_id:
            return None
        qs = qs.filter(hospital=user.hospital)
    return qs.first()


class DocumentViewSet(viewsets.ModelViewSet):
    serializer_class = DocumentSerializer
    permission_classes = [IsMohOrHospitalStaff]

    def get_queryset(self):
        user = self.request.user
        if user.role == "MOH":
            return Document.objects.all()
        if user.hospital_id:
            return Document.objects.filter(patient__hospital=user.hospital)
        return Document.objects.none()

    def _assert_patient_access(self, document):
        user = self.request.user
        if user.role == "MOH":
            return
        if document.patient.hospital_id != user.hospital_id:
            raise PermissionDenied("You do not have access to this document.")

    def create(self, request, *args, **kwargs):
        patient_id = request.data.get("patient")
        kind = request.data.get("kind", "lab_report")
        file = request.FILES.get("file")

        if not patient_id:
            return Response({"detail": "patient is required"}, status=400)

        patient = _scoped_patient(request.user, patient_id)
        if not patient:
            return Response({"detail": "patient not found"}, status=404)

        doc = Document.objects.create(
            patient=patient,
            uploaded_by=request.user if request.user.is_authenticated else None,
            kind=kind,
            file=file,
            status="processing",
            ocr_started_at=timezone.now(),
        )

        time.sleep(1)

        for k, v, c in MOCK_FIELDS:
            ExtractedField.objects.create(document=doc, field_key=k, field_value=v, confidence=c)
        if kind in ("imaging", "radiology_report"):
            for t, d, s, c in MOCK_FINDINGS:
                ImagingFinding.objects.create(document=doc, title=t, description=d, severity=s, confidence=c)

        doc.status = "processed"
        doc.ocr_completed_at = timezone.now()
        doc.save()

        return Response(DocumentSerializer(doc).data, status=201)

    def update(self, request, *args, **kwargs):
        document = self.get_object()
        self._assert_patient_access(document)
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        document = self.get_object()
        self._assert_patient_access(document)
        return super().destroy(request, *args, **kwargs)


@api_view(["GET"])
@permission_classes([IsMohOrHospitalStaff])
def viability_for_patient(request, patient_id):
    patient = _scoped_patient(request.user, patient_id)
    if not patient:
        return Response({"detail": "patient not found"}, status=404)
    items = OrganViabilityAssessment.objects.filter(patient=patient)
    return Response(OrganViabilityAssessmentSerializer(items, many=True).data)


@api_view(["POST"])
@permission_classes([IsMohOrHospitalStaff])
def generate_viability(request):
    """Generate a fresh viability report (canned)."""
    patient_id = request.data.get("patient_id")
    document_id = request.data.get("document_id")
    if not patient_id:
        return Response({"detail": "patient_id required"}, status=400)

    patient = _scoped_patient(request.user, patient_id)
    if not patient:
        return Response({"detail": "patient not found"}, status=404)

    if document_id is not None:
        document_qs = Document.objects.filter(id=document_id, patient=patient)
        if not document_qs.exists():
            return Response({"detail": "document not found or does not belong to this patient"}, status=404)

    time.sleep(1)
    OrganViabilityAssessment.objects.filter(patient=patient, source_document_id=document_id).delete()
    created = []
    for organ, verdict, rationale, confidence in MOCK_VIABILITY:
        a = OrganViabilityAssessment.objects.create(
            patient=patient,
            source_document_id=document_id,
            organ=organ,
            verdict=verdict,
            rationale=rationale,
            confidence=confidence,
        )
        created.append(a)
    return Response(OrganViabilityAssessmentSerializer(created, many=True).data, status=201)

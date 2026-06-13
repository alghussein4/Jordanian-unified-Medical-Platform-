import logging
import time
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.notifications import notify
from apps.patients.models import Patient

from .models import Document, ExtractedField, ImagingFinding, OrganViabilityAssessment
from .serializers import DocumentSerializer, OrganViabilityAssessmentSerializer
from .vision_ai import analyse_image, VisionUnavailable

logger = logging.getLogger(__name__)


MOCK_VIABILITY = [
    ("kidney", "suitable", "eGFR 45 mL/min/1.73m², creatinine 1.4 mg/dL, no acute injury.", 0.88),
    ("liver",  "suitable", "ALT 38 U/L, bilirubin 0.9 mg/dL, no steatosis on imaging.",     0.91),
]


class DocumentUploadThrottle(ScopedRateThrottle):
    scope = "document_upload"


class PatientFileGenerateThrottle(ScopedRateThrottle):
    scope = "patient_file_generate"


class IsMohOrHospitalStaff(IsAuthenticated):
    """MOH or any hospital staff role.

    Delegates to the shared IsMoh + IsHospitalStaff so newly added staff roles
    (NURSE, RADIOLOGIST, NEUROLOGIST, HOSPITAL_COORDINATOR, etc.) are honored
    automatically. The single source of truth for the staff role set lives in
    apps.accounts.models.HOSPITAL_STAFF_ROLES.
    """

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        from apps.common.permissions import IsMoh, IsHospitalStaff
        return IsMoh().has_permission(request, view) or IsHospitalStaff().has_permission(request, view)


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

    def get_throttles(self):
        if self.action == "create":
            return [DocumentUploadThrottle()]
        return super().get_throttles()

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

    def create(self, request, *args, **kwargs):  # pylint: disable=too-many-branches,too-many-statements
        patient_id = request.data.get("patient")
        kind = request.data.get("kind", "lab_report")
        file = request.FILES.get("file")

        if not patient_id:
            return Response({"detail": "patient is required"}, status=400)

        patient = _scoped_patient(request.user, patient_id)
        if not patient:
            return Response({"detail": "patient not found"}, status=404)

        # Read the uploaded bytes once so we can both persist the file and
        # feed the same bytes to the vision model / scenario picker.
        filename = ""
        content_type = ""
        file_bytes = b""
        if file is not None:
            filename = getattr(file, "name", "") or ""
            content_type = getattr(file, "content_type", "") or ""
            try:
                file_bytes = file.read()
            finally:
                # Rewind so Django's storage backend can still write it out.
                try:
                    file.seek(0)
                except Exception:
                    pass

        # Issue 9: clinical text documents must be PDFs. Imaging (CT/MRI/US)
        # legitimately arrives as images, so it keeps its own handling.
        if file is not None and kind != "imaging":
            is_pdf = content_type == "application/pdf" or filename.lower().endswith(".pdf")
            if not is_pdf:
                return Response(
                    {"detail": "Only PDF documents are accepted"}, status=415
                )

        doc = Document.objects.create(
            patient=patient,
            uploaded_by=request.user if request.user.is_authenticated else None,
            kind=kind,
            file=file,
            status="processing",
            ocr_started_at=timezone.now(),
        )

        # Imaging uploads (CT/MRI/US) have no readable text — only structured
        # findings. Text-bearing documents (lab reports, prescriptions, dictated
        # radiology reports) get the OCR field extraction.
        if kind == "imaging":
            if file_bytes:
                try:
                    ai_findings, ai_meta = analyse_image(file_bytes, content_type, filename)
                    logger.info(
                        "Vision AI: %s findings (modality=%s, region=%s, model=%s) for %s",
                        len(ai_findings), ai_meta.get("modality"), ai_meta.get("body_region"),
                        ai_meta.get("model"), filename,
                    )
                    for title, description, severity, confidence in ai_findings:
                        ImagingFinding.objects.create(
                            document=doc, title=title, description=description,
                            severity=severity, confidence=confidence,
                        )
                except VisionUnavailable as e:
                    logger.warning(
                        "Vision AI unavailable for doc %s; no findings persisted: %s",
                        doc.id, e,
                    )
        else:
            # OCR + RAG branch: when the upload is a kidney/liver ultrasound
            # *report*, run Tesseract OCR + regex extraction + embeddings so
            # the doctor can ask BioMistral questions about it later.
            # Token-boundary match so e.g. "uterus_report.pdf" and
            # "status_report.pdf" do NOT trip the "us" token.
            import re as _re
            _name_tokens = set(_re.split(r"[^a-z0-9]+", filename.lower()))
            is_ultrasound = kind == "radiology_report" and bool(
                _name_tokens & {"kidney", "renal", "liver", "hepatic", "ultrasound", "us"}
            )

            if is_ultrasound and file_bytes:
                import tempfile
                import os as _os
                from apps.records.services.ocr import extract_text
                from apps.records.services.extractor import detect_organ_focus, extract_all_fields
                from apps.records.services.embeddings import chunk_text, embed_batch
                from apps.records.models import ReportChunk

                suffix = _os.path.splitext(filename)[1] or ".pdf"
                with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                    tmp.write(file_bytes)
                    tmp_path = tmp.name
                try:
                    raw_text = extract_text(tmp_path)
                finally:
                    try:
                        _os.unlink(tmp_path)
                    except Exception:
                        pass

                # Only extract from text we actually read. Fabricating fields
                # (e.g. "cysts_present: false") from an unreadable scan would
                # make every failed upload show an identical field set — the
                # caller surfaces "could not read" on an empty field list.
                raw_ok = bool(raw_text.strip())
                if not raw_ok:
                    raw_text = "(OCR produced no text — please check the uploaded file quality)"

                organ = detect_organ_focus(raw_text) if raw_ok else "other"
                doc.raw_text = raw_text
                doc.organ_focus = organ
                doc.save(update_fields=["raw_text", "organ_focus"])

                if raw_ok:
                    structured = extract_all_fields(raw_text, organ)
                    for field_key, field_data in structured.items():
                        ExtractedField.objects.create(
                            document=doc,
                            field_key=field_key,
                            field_value=str(field_data["value"]),
                            confidence=field_data["confidence"],
                        )

                chunks = chunk_text(raw_text) if raw_ok else []
                if chunks:
                    try:
                        vectors = embed_batch(chunks)
                        ReportChunk.objects.bulk_create([
                            ReportChunk(
                                document=doc,
                                chunk_index=i,
                                text=chunk,
                                embedding=vector,
                            )
                            for i, (chunk, vector) in enumerate(zip(chunks, vectors))
                        ])
                    except Exception as embed_err:
                        logger.warning(
                            "Embedding failed for doc %s: %s", doc.id, embed_err
                        )
            else:
                # Non-ultrasound text PDFs go through the Hugging Face document
                # understanding pipeline (Issue 13): pdfplumber text extraction
                # + zero-shot doc-type classification + extractive QA. Falls
                # back to deterministic mock extraction when HF is disabled or
                # unreachable, so the upload flow never breaks.
                from apps.records.services.hf_extract import analyse_pdf

                result = analyse_pdf(file_bytes, default_kind=kind)
                source = result["source"]
                if result.get("raw_text"):
                    doc.raw_text = result["raw_text"]
                    doc.save(update_fields=["raw_text"])
                for field_key, field_value, confidence in result["fields"]:
                    ExtractedField.objects.create(
                        document=doc,
                        field_key=field_key,
                        field_value=str(field_value),
                        confidence=confidence,
                        source=source,
                    )
                logger.info(
                    "Doc %s (kind=%s) extracted %s fields via %s.",
                    doc.id, kind, len(result["fields"]), source,
                )

        # Issue 9: flag the document if any extracted field is low-confidence so
        # the assigned doctor sees an "unclear — please verify" badge.
        if doc.extracted_fields.filter(confidence__lt=0.75).exists():
            doc.has_unclear_fields = True
            doc.save(update_fields=["has_unclear_fields"])

        doc.status = "processed"
        doc.ocr_completed_at = timezone.now()
        doc.save()

        # Round 2: notify the right hospital staff that a new document landed.
        try:
            self._fire_upload_notifications(request.user, doc)
        except Exception:
            # Notifications are best-effort; never break an upload.
            logger.exception("notification dispatch failed for document %s", doc.id)

        return Response(DocumentSerializer(doc).data, status=201)

    def _fire_upload_notifications(self, sender, doc):
        """Map (kind) -> (event, recipients) and dispatch."""
        hospital = doc.patient.hospital
        if doc.kind == "lab_report":
            # Doctor who registered the patient if known, otherwise all
            # doctors at the patient's hospital.
            recipients = []
            if getattr(doc.patient, "registered_by_id", None):
                recipients.append(doc.patient.registered_by)
            else:
                recipients = notify.doctors_at(hospital)
            notify.send_to_many(
                "lab_result_uploaded", recipients,
                case_id=doc.patient_id, case_type="patient",
                sender_user=sender if getattr(sender, "is_authenticated", False) else None,
                extra_context={"document_id": doc.id},
            )
        elif doc.kind == "imaging":
            recipients = notify.role_at(hospital, "RADIOLOGIST") or notify.doctors_at(hospital)
            notify.send_to_many(
                "imaging_result_uploaded", recipients,
                case_id=doc.patient_id, case_type="patient",
                sender_user=sender if getattr(sender, "is_authenticated", False) else None,
                extra_context={"document_id": doc.id},
            )
        elif doc.kind == "radiology_report":
            recipients = notify.doctors_at(hospital)
            notify.send_to_many(
                "radiology_report_signed", recipients,
                case_id=doc.patient_id, case_type="patient",
                sender_user=sender if getattr(sender, "is_authenticated", False) else None,
                extra_context={"document_id": doc.id},
            )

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


# ──────────────────────────────────────────────────────────────────────────
#  Round 2: AI-powered patient-file generation
# ──────────────────────────────────────────────────────────────────────────

@api_view(["POST"])
@permission_classes([IsMohOrHospitalStaff])
@throttle_classes([PatientFileGenerateThrottle])
def generate_patient_file_view(request):
    """POST /api/v1/records/patient-file/generate/

    Multipart form with ``patient_id`` and one or more ``files`` entries.
    Persists each file as a Document, runs the AI extraction pipeline, and
    returns the structured JSON + medical alerts in a single round-trip.
    """
    from .tasks import generate_patient_file as run_pipeline

    patient_id = request.data.get("patient_id")
    if not patient_id:
        return Response({"detail": "patient_id is required"}, status=400)
    patient = _scoped_patient(request.user, patient_id)
    if not patient:
        return Response({"detail": "patient not found"}, status=404)

    files = request.FILES.getlist("files") or []
    if not files:
        # Allow a single 'file' entry as a convenience for Postman.
        single = request.FILES.get("file")
        if single is not None:
            files = [single]
    if not files:
        return Response({"detail": "at least one file is required"}, status=400)

    document_ids = []
    for f in files:
        name = (getattr(f, "name", "") or "").lower()
        if any(k in name for k in ("ct", "mri", "xray", "x-ray", "scan", "us", "imaging")):
            kind = "imaging"
        elif any(k in name for k in ("lab", "blood", "cbc", "panel")):
            kind = "lab_report"
        elif any(k in name for k in ("rx", "prescription", "med")):
            kind = "prescription"
        elif any(k in name for k in ("radiology", "report")):
            kind = "radiology_report"
        else:
            kind = "lab_report"
        doc = Document.objects.create(
            patient=patient,
            uploaded_by=request.user if request.user.is_authenticated else None,
            kind=kind,
            file=f,
            status="processing",
            ocr_started_at=timezone.now(),
        )
        document_ids.append(doc.id)

    # Round 2: run synchronously so the caller receives the structured payload
    # in one round-trip. Round 3 will switch to .delay() + a polling endpoint.
    try:
        payload = run_pipeline(
            patient_id=patient.id,
            document_ids=document_ids,
            user_id=request.user.id if request.user.is_authenticated else None,
        )
    except ValueError as e:
        Document.objects.filter(id__in=document_ids).update(
            status="error", ocr_completed_at=timezone.now()
        )
        logger.warning("Patient-file pipeline: bad input: %s", e)
        return Response({"detail": str(e)}, status=400)
    except RuntimeError as e:
        Document.objects.filter(id__in=document_ids).update(
            status="error", ocr_completed_at=timezone.now()
        )
        logger.error("Patient-file pipeline failed: %s", e)
        return Response(
            {"detail": "AI extraction service is currently unavailable. Please try again later."},
            status=503,
        )

    # Mark the documents processed now that the pipeline is done.
    Document.objects.filter(id__in=document_ids).update(
        status="processed", ocr_completed_at=timezone.now()
    )
    payload["document_ids"] = document_ids
    return Response(payload, status=201)


# ──────────────────────────────────────────────────────────────────────────
#  Round 3: drag-and-drop patient file import (no patient_id required)
# ──────────────────────────────────────────────────────────────────────────

ALLOWED_IMPORT_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/jpg",
    "image/png",
}
ALLOWED_IMPORT_EXT = (".pdf", ".jpg", ".jpeg", ".png")
IMPORT_MAX_BYTES = 10 * 1024 * 1024  # also enforced by DATA_UPLOAD_MAX_MEMORY_SIZE


@api_view(["POST"])
@permission_classes([IsMohOrHospitalStaff])
def import_patient_file_view(request):
    """POST /api/v1/records/patient-file/import/

    Drag-and-drop entry point: extracts demographics + medical alerts from a
    single PDF/JPG/PNG. Looks up the national_id against existing patients +
    pre-registered donor portal entries, and returns a structured payload the
    frontend uses to render a review modal:

    ``{ extracted: {...}, medical_alerts: [...], existing_patient_id: int|null,
        is_pre_registered_donor: bool, organs_pledged: [...] }``
    """
    f = request.FILES.get("file")
    if not f:
        return Response({"detail": "file is required"}, status=400)

    name = (getattr(f, "name", "") or "").lower()
    ctype = (getattr(f, "content_type", "") or "").lower()
    size = getattr(f, "size", 0) or 0
    if size > IMPORT_MAX_BYTES:
        return Response({"detail": "File exceeds the 10MB limit."}, status=413)
    if ctype and ctype not in ALLOWED_IMPORT_TYPES and not name.endswith(ALLOWED_IMPORT_EXT):
        return Response({"detail": "Only PDF, JPG and PNG files are accepted."}, status=415)
    if not ctype and not name.endswith(ALLOWED_IMPORT_EXT):
        return Response({"detail": "Only PDF, JPG and PNG files are accepted."}, status=415)

    # Real on-device extraction (no fabricated data ever).
    file_bytes = b""
    try:
        file_bytes = f.read()
    finally:
        try:
            f.seek(0)
        except Exception:
            pass

    from apps.records.services import local_extract
    from apps.records.services.hf_extract import extract_pdf_text, _ocr_pdf_bytes

    raw_text = ""
    if name.endswith(".pdf") or ctype == "application/pdf":
        raw_text = extract_pdf_text(file_bytes) or _ocr_pdf_bytes(file_bytes)
    else:
        import tempfile as _tf
        import os as _os
        from apps.records.services.ocr import extract_text as _ocr_image
        suffix = _os.path.splitext(name)[1] or ".png"
        tmp_path = None
        try:
            with _tf.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(file_bytes)
                tmp_path = tmp.name
            raw_text = (_ocr_image(tmp_path) or "").strip()
        except Exception:
            raw_text = ""
        finally:
            if tmp_path:
                try:
                    _os.unlink(tmp_path)
                except Exception:
                    pass

    fields = {k: v for k, v, _c in local_extract.extract_fields(raw_text)}
    demographics = {
        "national_id": fields.get("national_id", ""),
        "full_name_en": fields.get("patient_name", ""),
        "dob": fields.get("date_of_birth", ""),
        "blood_type": fields.get("blood_type", ""),
        "primary_diagnosis": "",
    }
    _demo_keys = {"patient_name", "national_id", "date_of_birth", "blood_type", "sex"}
    labs = [{"key": k, "value": v} for k, v in fields.items() if k not in _demo_keys]

    # Derive alerts from the actual extracted values (never canned text).
    medical_alerts = []
    if not raw_text.strip():
        medical_alerts.append({
            "severity": "high",
            "message": "Could not read this document. Please upload a clearer PDF or image.",
        })
    else:
        def _num(key):
            try:
                return float(fields.get(key, "") or 0)
            except (TypeError, ValueError):
                return 0.0
        cr = _num("creatinine_mg_dl")
        if cr > 1.3:
            medical_alerts.append({"severity": "high", "message": f"Elevated creatinine {cr} mg/dL — assess renal function."})
        bil = _num("bilirubin_mg_dl")
        if bil > 1.2:
            medical_alerts.append({"severity": "medium", "message": f"Elevated bilirubin {bil} mg/dL — assess hepatic function."})
        hb = _num("hemoglobin_g_dl")
        if 0 < hb < 10:
            medical_alerts.append({"severity": "medium", "message": f"Low hemoglobin {hb} g/dL — anaemia."})

    # Cross-reference national_id with existing patients (scoped) and donor portal.
    existing_patient_id = None
    existing_at_other_hospital = False
    is_pre_registered_donor = False
    organs_pledged = []
    nid = demographics["national_id"]
    if nid:
        # Round 3 fix: do an UNSCOPED lookup so we can warn the caller about
        # duplicates that live at another hospital. Without this, the caller
        # would proceed to POST /patients/ and crash with IntegrityError on
        # the unique national_id constraint.
        existing_any = Patient.objects.filter(national_id=nid).first()
        if existing_any:
            same_hospital = (
                request.user.role == "MOH"
                or (request.user.hospital_id and existing_any.hospital_id == request.user.hospital_id)
            )
            if same_hospital:
                existing_patient_id = existing_any.id
            else:
                existing_at_other_hospital = True
        try:
            from apps.portal.models import DonorRegistration
            reg = DonorRegistration.objects.filter(national_id=nid).order_by("-id").first()
            if reg:
                is_pre_registered_donor = True
                organs_pledged = list(reg.organs_pledged or [])
        except Exception:
            pass

    return Response({
        "extracted": demographics,
        "labs": labs,
        "medical_alerts": medical_alerts,
        "existing_patient_id": existing_patient_id,
        "existing_at_other_hospital": existing_at_other_hospital,
        "is_pre_registered_donor": is_pre_registered_donor,
        "organs_pledged": organs_pledged,
        "filename": getattr(f, "name", ""),
    }, status=200)


# ──────────────────────────────────────────────────────────────────────────
#  OCR + RAG: ask a clinical question over stored report chunks
# ──────────────────────────────────────────────────────────────────────────

@api_view(["POST"])
@permission_classes([IsMohOrHospitalStaff])
def ask_report_question(request):
    """POST /api/v1/records/ask/

    Body: {"patient_id": int, "question": str}
    Returns: {"answer": str, "citations": [...], "model_used": str, "chunks_retrieved": int}
    """
    patient_id = request.data.get("patient_id")
    question = (request.data.get("question") or "").strip()

    if not patient_id:
        return Response({"detail": "patient_id is required"}, status=400)
    if not question:
        return Response({"detail": "question is required"}, status=400)
    if len(question) > 500:
        return Response({"detail": "question must be under 500 characters"}, status=400)

    patient = _scoped_patient(request.user, patient_id)
    if not patient:
        return Response({"detail": "patient not found"}, status=404)

    from apps.records.services.rag import answer_question
    result = answer_question(patient_id=patient.id, question=question)
    return Response(result, status=200)

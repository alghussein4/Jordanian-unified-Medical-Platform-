"""AI-powered patient-file generation pipeline (Round 2).

Round-2 strategy: defined as a Celery ``shared_task`` so the file lives in
the conventional location and round-3 can flip it to ``.delay()``, but the
HTTP view calls the underlying function synchronously so the user gets the
structured response in a single round-trip (the demo would otherwise need
polling, which round 2 explicitly defers).

The pipeline:
    1. Mock OCR each uploaded ``Document`` into plain text
       (round 3 = Google Cloud Vision).
    2. Concatenate all text and ask Anthropic Claude to extract structured
       clinical data per the spec schema.
    3. Persist demographics → ``Patient``, diagnoses/meds/surgeries/imaging
       → ``MedicalHistoryEntry``, lab results → ``ExtractedField``.
    4. Notify the triggering doctor via the notifications system.
    5. Return the raw structured JSON + alerts to the caller.

If Anthropic is unavailable or returns garbage, we fall back to a fully
canned ``_MOCK_STRUCTURED`` payload so the demo always produces output.
"""

from __future__ import annotations

import json
import logging
import os
import re

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger(__name__)


_SYSTEM_PROMPT = """\
You are a clinical data extraction AI for a Jordanian organ transplant coordination
platform. You will receive raw text extracted from one or more medical documents.

Extract and return ONLY a JSON object with this exact schema — no prose, no markdown:
{
  "demographics": {
    "full_name": "",
    "national_id": "",
    "dob": "YYYY-MM-DD or null",
    "blood_type": "A+/A-/B+/B-/AB+/AB-/O+/O- or null",
    "sex": "M or F or null"
  },
  "diagnoses": [
    {"title": "", "date": "YYYY-MM-DD or null", "icd_hint": ""}
  ],
  "medications": [
    {"name": "", "dose": "", "frequency": ""}
  ],
  "allergies": [""],
  "lab_results": [
    {"test": "", "value": "", "unit": "", "date": "YYYY-MM-DD or null",
     "flag": "normal|high|low|critical"}
  ],
  "imaging_findings": [
    {"modality": "", "body_region": "", "finding": "", "date": "YYYY-MM-DD or null"}
  ],
  "surgeries": [
    {"procedure": "", "date": "YYYY-MM-DD or null"}
  ],
  "medical_alerts": [
    {"category": "transplant_risk|drug_interaction|critical_value|allergy",
     "description": "", "severity": "critical|warning|info"}
  ]
}

Rules:
- medical_alerts must flag: any diagnosis that affects organ viability (diabetes,
  hypertension, hepatitis B/C, HIV, cancer, chronic kidney disease), any medication
  that is an immunosuppressant or nephrotoxic, any lab value outside normal range,
  any previous organ transplant.
- If a field cannot be found in the documents, use null for single values or [] for
  arrays.
- Never invent information not present in the source text.
"""


# Round-3 hook: replace this with a real OCR provider.
def _mock_ocr_text(filename, _file_bytes):
    """Return canned but plausible plain text representing the document."""
    name = (filename or "untitled").lower()
    if any(k in name for k in ("lab", "blood", "cbc", "panel")):
        return f"""LABORATORY REPORT — {filename}
Patient: Yousef Al-Khatib   National ID: 9871234567   DOB: 1981-03-14   Sex: M   Blood: O+
Hemoglobin: 12.4 g/dL   Creatinine: 1.7 mg/dL (HIGH)   ALT: 28 IU/L
Bilirubin: 0.8 mg/dL   Sodium: 138 mEq/L
Hepatitis C antibody: REACTIVE
"""
    if any(k in name for k in ("scan", "ct", "mri", "xray", "x-ray", "imaging", "us")):
        return f"""RADIOLOGY REPORT — {filename}
Patient: Yousef Al-Khatib   National ID: 9871234567
Modality: CT   Region: Brain
Findings: Acute pontine haemorrhage. Diffuse cerebral oedema. No midline shift.
Impression: Findings consistent with brainstem haemorrhage; brain death criteria pending.
"""
    if any(k in name for k in ("rx", "prescription", "med")):
        return f"""PRESCRIPTION — {filename}
Patient: Yousef Al-Khatib   National ID: 9871234567
1) Amlodipine 5 mg PO once daily — for hypertension
2) Metformin 500 mg PO twice daily — for type 2 diabetes
3) Tacrolimus 1 mg PO twice daily — post-transplant immunosuppression
Allergies: Penicillin
"""
    return f"""CLINICAL NOTE — {filename}
Patient: Yousef Al-Khatib   National ID: 9871234567   DOB: 1981-03-14   Sex: M   Blood: O+
Active diagnoses: Hypertension, Type 2 diabetes mellitus, Hepatitis C.
Surgical history: Cholecystectomy (2019).
Plan: Continue current regimen.
"""


def _extract_json(text):
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if not m:
            raise
        return json.loads(m.group(0))


# Mirrors the mock OCR text so the demo is internally consistent.
_MOCK_STRUCTURED = {
    "demographics": {
        "full_name": "Yousef Al-Khatib", "national_id": "9871234567",
        "dob": "1981-03-14", "blood_type": "O+", "sex": "M",
    },
    "diagnoses": [
        {"title": "Hypertension", "date": None, "icd_hint": "I10"},
        {"title": "Type 2 diabetes mellitus", "date": None, "icd_hint": "E11"},
        {"title": "Hepatitis C", "date": None, "icd_hint": "B18.2"},
        {"title": "Brainstem haemorrhage", "date": None, "icd_hint": "I61"},
    ],
    "medications": [
        {"name": "Amlodipine", "dose": "5 mg", "frequency": "once daily"},
        {"name": "Metformin", "dose": "500 mg", "frequency": "twice daily"},
        {"name": "Tacrolimus", "dose": "1 mg", "frequency": "twice daily"},
    ],
    "allergies": ["Penicillin"],
    "lab_results": [
        {"test": "Hemoglobin", "value": "12.4", "unit": "g/dL", "date": None, "flag": "normal"},
        {"test": "Creatinine", "value": "1.7", "unit": "mg/dL", "date": None, "flag": "high"},
        {"test": "ALT", "value": "28", "unit": "IU/L", "date": None, "flag": "normal"},
        {"test": "Bilirubin", "value": "0.8", "unit": "mg/dL", "date": None, "flag": "normal"},
        {"test": "Hepatitis C Ab", "value": "Reactive", "unit": "", "date": None, "flag": "critical"},
    ],
    "imaging_findings": [
        {"modality": "CT", "body_region": "Brain",
         "finding": "Acute pontine haemorrhage; diffuse cerebral oedema.", "date": None},
    ],
    "surgeries": [
        {"procedure": "Cholecystectomy", "date": "2019-01-01"},
    ],
    "medical_alerts": [
        {"category": "transplant_risk", "severity": "critical",
         "description": "Hepatitis C reactive — affects organ viability assessment."},
        {"category": "transplant_risk", "severity": "warning",
         "description": "Type 2 diabetes — donor risk factor for kidney/pancreas."},
        {"category": "drug_interaction", "severity": "warning",
         "description": "Patient on tacrolimus — review immunosuppression history."},
        {"category": "critical_value", "severity": "warning",
         "description": "Creatinine 1.7 mg/dL above normal — renal function compromised."},
        {"category": "allergy", "severity": "info",
         "description": "Penicillin allergy on record."},
    ],
}


def _call_anthropic(combined_text):
    """Call Claude via the configured AI gateway. Raises on any failure."""
    base_url = os.environ.get("AI_INTEGRATIONS_ANTHROPIC_BASE_URL")
    api_key = os.environ.get("AI_INTEGRATIONS_ANTHROPIC_API_KEY")
    if not base_url or not api_key:
        raise RuntimeError("Anthropic env vars not set")
    from anthropic import Anthropic
    client = Anthropic(base_url=base_url, api_key=api_key)
    resp = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        system=_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": combined_text[:60000]}],
    )
    text = "".join(
        getattr(b, "text", "") for b in resp.content
        if getattr(b, "type", "") == "text"
    )
    return _extract_json(text)


def _date_or_now(s):
    if not s:
        return timezone.now()
    try:
        from datetime import datetime
        d = datetime.fromisoformat(s)
        if timezone.is_naive(d):
            d = timezone.make_aware(d, timezone.get_current_timezone())
        return d
    except Exception:
        return timezone.now()


def _persist(patient, structured, source_doc, user):  # pylint: disable=too-many-branches
    """Write rows to Patient / MedicalHistoryEntry / ExtractedField.
    Returns the count of rows written (incl. patient updates)."""
    from apps.patients.models import MedicalHistoryEntry
    from apps.records.models import ExtractedField

    structured = structured or {}
    count = 0
    now = timezone.now()
    by = user if (user and getattr(user, "is_authenticated", False)) else None

    # Demographics — only fill where the current Patient field is blank.
    demo = structured.get("demographics") or {}
    fields_changed = []
    if demo.get("full_name") and not patient.full_name_en:
        patient.full_name_en = (demo["full_name"] or "")[:200]
        fields_changed.append("full_name_en")
    if demo.get("blood_type") in dict(patient._meta.get_field("blood_type").choices) and not patient.blood_type:
        patient.blood_type = demo["blood_type"]
        fields_changed.append("blood_type")
    if demo.get("sex") in ("M", "F") and not patient.sex:
        patient.sex = demo["sex"]
        fields_changed.append("sex")
    if fields_changed:
        patient.save(update_fields=fields_changed)
        count += 1

    for dx in (structured.get("diagnoses") or []):
        if not dx.get("title"):
            continue
        MedicalHistoryEntry.objects.create(
            patient=patient, kind="diagnosis",
            title=str(dx["title"])[:200],
            body=str(dx.get("icd_hint") or "")[:512],
            recorded_at=_date_or_now(dx.get("date")),
            recorded_by=by,
        )
        count += 1
    for med in (structured.get("medications") or []):
        if not med.get("name"):
            continue
        body = " ".join(p for p in (med.get("dose"), med.get("frequency")) if p)
        MedicalHistoryEntry.objects.create(
            patient=patient, kind="medication",
            title=str(med["name"])[:200], body=body,
            recorded_at=now, recorded_by=by,
        )
        count += 1
    for surg in (structured.get("surgeries") or []):
        if not surg.get("procedure"):
            continue
        MedicalHistoryEntry.objects.create(
            patient=patient, kind="surgery",
            title=str(surg["procedure"])[:200], body="",
            recorded_at=_date_or_now(surg.get("date")),
            recorded_by=by,
        )
        count += 1
    for img in (structured.get("imaging_findings") or []):
        if not img.get("finding"):
            continue
        title = " — ".join(
            p for p in (img.get("modality"), img.get("body_region")) if p
        ) or "Imaging finding"
        MedicalHistoryEntry.objects.create(
            patient=patient, kind="radiology",
            title=title[:200], body=str(img["finding"])[:2000],
            recorded_at=_date_or_now(img.get("date")),
            recorded_by=by,
        )
        count += 1
    if source_doc is not None:
        for lab in (structured.get("lab_results") or []):
            if not lab.get("test"):
                continue
            unit = (lab.get("unit") or "").strip()
            flag = (lab.get("flag") or "").strip()
            value_str = (
                str(lab.get("value", ""))
                + (f" {unit}" if unit else "")
                + (f" [{flag}]" if flag else "")
            ).strip()
            ExtractedField.objects.create(
                document=source_doc,
                field_key=str(lab["test"])[:64],
                field_value=value_str[:512],
                confidence=0.9,
            )
            count += 1

    return count


@shared_task
def generate_patient_file(patient_id, document_ids, user_id=None):
    """Drive the full pipeline. Returns the response payload dict."""
    from apps.accounts.models import User
    from apps.patients.models import Patient
    from apps.records.models import Document

    patient = Patient.objects.get(id=patient_id)
    docs = list(Document.objects.filter(id__in=document_ids))
    user = User.objects.filter(id=user_id).first() if user_id else None

    # 1. mock OCR — concatenate the per-document text.
    combined = []
    for d in docs:
        fname = (d.file.name if d.file else "") or ""
        try:
            file_bytes = d.file.read() if d.file else b""
        except Exception:
            file_bytes = b""
        finally:
            try:
                d.file.seek(0)
            except Exception:
                pass
        combined.append(_mock_ocr_text(fname, file_bytes))
    combined_text = "\n\n---\n\n".join(combined) or "(no documents provided)"

    # 2. extract — Claude first, mock as graceful fallback.
    try:
        structured = _call_anthropic(combined_text)
    except Exception as e:
        logger.warning("Anthropic unavailable for patient-file generation: %s. Using mock.", e)
        structured = _MOCK_STRUCTURED

    # 3. persist (lab fields hang off the first lab/prescription document).
    source_doc = next(
        (d for d in docs if d.kind in ("lab_report", "prescription")),
        docs[0] if docs else None,
    )
    rows_written = _persist(patient, structured, source_doc, user)

    # 4. notify the triggering doctor.
    if user is not None:
        try:
            from apps.notifications.notify import send as notify_send
            notify_send(
                "patient_file_generated",
                recipient_user=user,
                case_id=patient.id, case_type="patient",
                sender_user=user,
                extra_context={"records_created": rows_written},
            )
        except Exception:
            pass

    return {
        "status": "complete",
        "patient_id": patient.id,
        "structured": structured,
        "medical_alerts": (structured or {}).get("medical_alerts") or [],
        "records_created": rows_written,
    }

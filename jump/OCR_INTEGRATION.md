# OCR Integration Guide for JUMP

This document explains exactly where and how to plug a real OCR engine into the
JUMP platform. The current system runs against a **canned mock** that returns
fixed extracted fields after a 1-second delay — perfect for the UI demo, but
ready to be swapped for the real implementation.

---

## 1. The contract (what the API already promises)

The OCR feature is exposed through the **Records / Documents** endpoint:

```
POST /api/v1/records/documents/
Content-Type: multipart/form-data
Authorization: Bearer <jwt>

Fields:
  patient   (int, required)  – patient id this document belongs to
  kind      (string)         – one of: prescription | lab_report | radiology_report | imaging
  file      (file, optional) – the uploaded file (PDF, JPG, PNG, DICOM, etc.)
```

**Response (201 Created):**

```jsonc
{
  "id": 17,
  "patient": 4,
  "kind": "imaging",
  "status": "processed",
  "ocr_started_at": "2026-04-25T19:35:46.123Z",
  "ocr_completed_at": "2026-04-25T19:35:47.640Z",
  "extracted_fields": [
    { "field_key": "patient_name",  "field_value": "Yousef Al-Khatib", "confidence": 0.97 },
    { "field_key": "national_id",   "field_value": "9871234567",       "confidence": 0.99 },
    { "field_key": "blood_type",    "field_value": "O+",               "confidence": 0.98 },
    { "field_key": "hemoglobin_g_dl", "field_value": "12.4",           "confidence": 0.96 }
    // …
  ],
  "imaging_findings": [
    {
      "title": "Brainstem haemorrhage",
      "description": "Acute haemorrhage at the pontine level…",
      "severity": "critical",   // info | warning | critical
      "confidence": 0.93
    }
    // …
  ]
}
```

The frontend (`jump/frontend/src/pages/hospital/OcrImaging.jsx` and
`Records.jsx`) consumes exactly this shape — so as long as the response keys
match, no UI changes are required.

---

## 2. Where to plug in the real OCR

Open **`jump/backend/apps/records/views.py`** and look for `DocumentViewSet.create`:

```python
class DocumentViewSet(viewsets.ModelViewSet):
    ...
    def create(self, request, *args, **kwargs):
        patient_id = request.data.get("patient")
        kind = request.data.get("kind", "lab_report")
        file = request.FILES.get("file")
        ...
        doc = Document.objects.create(
            patient=patient,
            uploaded_by=request.user,
            kind=kind,
            file=file,
            status="processing",
            ocr_started_at=timezone.now(),
        )

        # ⬇⬇⬇ REPLACE THIS BLOCK WITH THE REAL OCR CALL ⬇⬇⬇
        time.sleep(1)

        for k, v, c in MOCK_FIELDS:
            ExtractedField.objects.create(document=doc, field_key=k,
                                          field_value=v, confidence=c)
        if kind in ("imaging", "radiology_report"):
            for t, d, s, c in MOCK_FINDINGS:
                ImagingFinding.objects.create(document=doc, title=t,
                                              description=d, severity=s,
                                              confidence=c)
        # ⬆⬆⬆ END REPLACE                                  ⬆⬆⬆

        doc.status = "processed"
        doc.ocr_completed_at = timezone.now()
        doc.save()

        return Response(DocumentSerializer(doc).data, status=201)
```

The block between the two arrow lines is the **only** thing your friend
needs to replace.

### 2a. The replacement should look like:

```python
from apps.records.ocr_engine import run_ocr  # <-- new module they create

ocr_result = run_ocr(file, kind=kind)        # synchronous; returns dict

for field in ocr_result["fields"]:
    ExtractedField.objects.create(
        document=doc,
        field_key=field["key"],
        field_value=field["value"],
        confidence=field["confidence"],
    )

if kind in ("imaging", "radiology_report"):
    for finding in ocr_result.get("findings", []):
        ImagingFinding.objects.create(
            document=doc,
            title=finding["title"],
            description=finding.get("description", ""),
            severity=finding.get("severity", "info"),
            confidence=finding["confidence"],
        )
```

### 2b. Recommended file layout for the friend's work

Create a new module so the OCR engine is decoupled from the view:

```
jump/backend/apps/records/
├── ocr_engine/
│   ├── __init__.py        # exports run_ocr(file, kind) -> dict
│   ├── pipeline.py        # text extraction + post-processing
│   ├── parsers/
│   │   ├── lab_report.py
│   │   ├── prescription.py
│   │   └── radiology.py
│   └── models.py          # any ML model loading
```

`run_ocr(file, kind)` should return:

```python
{
    "fields":   [{"key": str, "value": str, "confidence": float}, ...],
    "findings": [{"title": str, "description": str,
                  "severity": "info"|"warning"|"critical",
                  "confidence": float}, ...]   # only for imaging/radiology
}
```

---

## 3. Async-friendly variant (recommended for slow OCR)

If the real OCR takes more than ~2 seconds per document, do **not** block the
HTTP request. JUMP already runs Celery + Redis, so dispatch a background task
and return `status="processing"` immediately:

1. In `apps/records/tasks.py`:

   ```python
   from celery import shared_task
   from django.utils import timezone

   from .ocr_engine import run_ocr
   from .models import Document, ExtractedField, ImagingFinding

   @shared_task
   def process_document_ocr(document_id: int):
       doc = Document.objects.get(pk=document_id)
       try:
           result = run_ocr(doc.file, kind=doc.kind)
           for f in result["fields"]:
               ExtractedField.objects.create(
                   document=doc,
                   field_key=f["key"],
                   field_value=f["value"],
                   confidence=f["confidence"],
               )
           for f in result.get("findings", []):
               ImagingFinding.objects.create(
                   document=doc,
                   title=f["title"],
                   description=f.get("description", ""),
                   severity=f.get("severity", "info"),
                   confidence=f["confidence"],
               )
           doc.status = "processed"
       except Exception as exc:
           doc.status = "failed"
       finally:
           doc.ocr_completed_at = timezone.now()
           doc.save()
   ```

2. In `views.py`, replace the inline OCR block with:

   ```python
   from .tasks import process_document_ocr
   process_document_ocr.delay(doc.id)
   ```

3. The frontend currently shows the OCR result returned from the initial
   POST. To support async results without UI changes, either (a) keep the
   POST blocking by `.get(timeout=30)` on the AsyncResult, or (b) add a
   small polling loop in `OcrImaging.jsx` / `Records.jsx` that re-fetches
   `GET /api/v1/records/documents/<id>/` every 2 s while `status === "processing"`.

---

## 4. Local dev / testing

The Celery worker + beat are already running as workflows
(`Celery Worker`, `Celery Beat`). To test the real OCR:

```bash
# From the workspace root
cd jump/backend
python manage.py shell
>>> from apps.records.tasks import process_document_ocr
>>> process_document_ocr.delay(1)   # process document id 1
```

Look at `Celery Worker` workflow logs to see the task execute.

A quick UI smoke test:
1. Sign in as `doctor@jump.jo` (password `JumpDemo!2026`).
2. Go to `/app/imaging` (or `/app/records`).
3. Pick a patient, upload a file, click **Analyse**.
4. The "Findings" panel should populate with the engine's output.

---

## 5. Files your friend should know about

| File | Purpose |
|------|---------|
| `jump/backend/apps/records/views.py` | OCR endpoint — replace the mock block here |
| `jump/backend/apps/records/models.py` | `Document`, `ExtractedField`, `ImagingFinding` models — already migrated |
| `jump/backend/apps/records/serializers.py` | API response shape — only edit if the response contract needs to change |
| `jump/frontend/src/pages/hospital/OcrImaging.jsx` | Imaging upload UI |
| `jump/frontend/src/pages/hospital/Records.jsx` | Generic document UI |
| `jump/backend/jump/celery.py` | Celery app — already wired |

---

## 6. Things to NOT change

- The endpoint URL (`POST /api/v1/records/documents/`) and the response keys
  (`extracted_fields`, `imaging_findings`, `confidence`, `severity`). The UI
  depends on them.
- Authentication / role checks (`IsMohOrHospitalStaff`). Patients are scoped
  per hospital; OCR must continue to call `_scoped_patient(...)`.
- Audit logging (`apps.common.audit.record`) if you add new sensitive
  endpoints — call `record(request, "records.ocr", "Document", doc.id, ...)`.

---

## TL;DR for your friend

> Open `jump/backend/apps/records/views.py`, find the `time.sleep(1)` line
> inside `DocumentViewSet.create`, and replace the block between the two
> "REPLACE THIS BLOCK" comments with a call to your real OCR engine. Make
> sure each extracted field becomes an `ExtractedField` row and each imaging
> observation becomes an `ImagingFinding` row on the new `Document`. The rest
> of the system — UI, auth, storage, audit, status tracking — already works.

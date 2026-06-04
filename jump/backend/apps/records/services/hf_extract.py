"""Document understanding for uploaded clinical PDFs.

Pipeline:
  1. Extract text from the PDF with ``pdfplumber`` (falls back to on-device
     Tesseract OCR for scanned / image-only PDFs).
  2. LOCAL-FIRST extraction: deterministic regex medical extractor in
     ``local_extract`` runs entirely on-device — no patient data leaves the
     server. This is always the reliable floor.
  3. OPTIONAL augmentation: only when ``RECORDS_AI_PHI_PROCESSING_ENABLED=true``
     AND ``HF_TOKEN`` is set, the Hugging Face Inference API fills any gaps the
     regex layer missed (zero-shot doc-type + extractive QA). Local results
     always take precedence.

We never return hardcoded/fabricated values. If the document cannot be read,
we return an empty field list and the caller surfaces "could not read" rather
than inventing data.
"""

import io
import logging
import os
import tempfile

from . import local_extract

logger = logging.getLogger(__name__)

DOC_TYPE_LABELS = [
    "lab_report",
    "prescription",
    "radiology_report",
    "discharge_summary",
    "consent_form",
]

CLASSIFY_MODEL = "facebook/bart-large-mnli"
QA_MODEL = "deepset/roberta-base-squad2"

# (field_key, question) pairs for extractive QA — only used to fill gaps the
# deterministic local extractor did not already cover.
QA_FIELDS = [
    ("patient_name", "What is the patient's name?"),
    ("blood_type", "What is the patient's blood type?"),
    ("creatinine_mg_dl", "What is the creatinine level?"),
    ("bilirubin_mg_dl", "What is the bilirubin level?"),
    ("hemoglobin_g_dl", "What is the hemoglobin level?"),
    ("gfr", "What is the GFR?"),
]


def extract_pdf_text(file_bytes):
    """Return concatenated text from a PDF byte string ("" on failure)."""
    if not file_bytes:
        return ""
    try:
        import pdfplumber
    except ImportError:
        logger.warning("pdfplumber not installed — cannot extract PDF text.")
        return ""
    try:
        parts = []
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            for page in pdf.pages:
                parts.append(page.extract_text() or "")
        return "\n".join(parts).strip()
    except Exception as exc:  # corrupt / image-only PDF
        logger.warning("pdfplumber failed to read PDF: %s", exc)
        return ""


def _ocr_pdf_bytes(file_bytes):
    """On-device Tesseract OCR for scanned / image-only PDFs ("" on failure)."""
    if not file_bytes:
        return ""
    try:
        from .ocr import extract_text
    except Exception as exc:
        logger.warning("OCR service unavailable: %s", exc)
        return ""
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp.write(file_bytes)
            tmp_path = tmp.name
        return (extract_text(tmp_path) or "").strip()
    except Exception as exc:
        logger.warning("OCR fallback failed: %s", exc)
        return ""
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


def _hf_augment(raw_text, existing_keys):
    """Best-effort gap-fill via the HF Inference API. Returns list of
    (key, value, confidence). Only called when PHI processing is enabled."""
    out = []
    try:
        from huggingface_hub import InferenceClient

        hf_token = os.environ.get("HF_TOKEN", "").strip()
        client = InferenceClient(token=hf_token)
        context = raw_text[:4000]
        for key, question in QA_FIELDS:
            if key in existing_keys:
                continue
            try:
                ans = client.question_answering(
                    question=question, context=context, model=QA_MODEL
                )
                value = getattr(ans, "answer", None) or ans.get("answer", "")
                score = getattr(ans, "score", None)
                if score is None:
                    score = ans.get("score", 0.0)
                value = (value or "").strip()
                if value and float(score) >= 0.2:
                    out.append((key, value[:512], round(float(score), 2)))
            except Exception as exc:
                logger.warning("HF QA failed for %s: %s", key, exc)
    except Exception as exc:
        logger.warning("Hugging Face augmentation unavailable: %s", exc)
    return out


def analyse_pdf(file_bytes, default_kind="lab_report"):
    """Extract fields from a clinical PDF, local-first.

    Returns ``{"doc_type", "fields": [(key, value, confidence)], "source",
    "raw_text"}``. ``source`` is "local", "local+huggingface", or "none".
    Never fabricates data.
    """
    raw_text = extract_pdf_text(file_bytes)
    if not raw_text:
        raw_text = _ocr_pdf_bytes(file_bytes)

    if not raw_text:
        return {"doc_type": default_kind, "fields": [], "source": "none", "raw_text": ""}

    # 1. Local deterministic extraction (always, on-device).
    fields = local_extract.extract_fields(raw_text)
    source = "local"
    existing = {k for k, _v, _c in fields}

    # 2. Optional HF augmentation (external) — only when explicitly enabled.
    phi_enabled = (
        os.environ.get("RECORDS_AI_PHI_PROCESSING_ENABLED", "").strip().lower() == "true"
    )
    hf_token = os.environ.get("HF_TOKEN", "").strip()
    if phi_enabled and hf_token:
        augmented = _hf_augment(raw_text, existing)
        if augmented:
            fields = fields + augmented
            source = "local+huggingface"
    elif not phi_enabled:
        logger.info(
            "RECORDS_AI_PHI_PROCESSING_ENABLED not set — using on-device "
            "extraction only (no external augmentation)."
        )

    return {
        "doc_type": default_kind,
        "fields": fields,
        "source": source,
        "raw_text": raw_text,
    }

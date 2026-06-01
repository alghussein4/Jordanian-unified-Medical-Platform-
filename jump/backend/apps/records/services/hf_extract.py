"""Hugging Face powered document understanding for uploaded PDFs.

Pipeline (Issue 13):
  1. Extract text from the PDF with ``pdfplumber``.
  2. Zero-shot classify the document type with ``facebook/bart-large-mnli``.
  3. Pull key medical values with extractive QA (``deepset/roberta-base-squad2``).

Patient data only leaves the platform when BOTH explicit opt-ins are present
(mirrors apps.records.services.rag):
  * ``RECORDS_AI_PHI_PROCESSING_ENABLED=true`` — operator confirms a
    data-processing agreement covers the transfer.
  * ``HF_TOKEN`` — authenticates to Hugging Face.

If either opt-in is missing, the PDF text is empty, or the Inference API is
unreachable, we fall back to deterministic mock extraction so the upload flow
never breaks. Every returned field carries the ``source`` it came from
(``"huggingface"`` or ``"mock"``).
"""

import io
import logging
import os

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

# (field_key, question) pairs for extractive QA.
QA_FIELDS = [
    ("patient_name", "What is the patient's name?"),
    ("blood_type", "What is the patient's blood type?"),
    ("creatinine_mg_dl", "What is the creatinine level?"),
    ("bilirubin_mg_dl", "What is the bilirubin level?"),
    ("hemoglobin_g_dl", "What is the hemoglobin level?"),
    ("gfr", "What is the GFR?"),
    ("medications", "What medications is the patient taking?"),
]

# Deterministic fallback used when HF is disabled / unavailable.
MOCK_FIELDS = [
    ("patient_name", "Yousef Al-Khatib", 0.97),
    ("national_id", "9871234567", 0.99),
    ("date_of_birth", "1981-03-14", 0.94),
    ("blood_type", "O+", 0.98),
    ("primary_diagnosis", "Cerebrovascular accident — brainstem haemorrhage", 0.91),
    ("hemoglobin_g_dl", "12.4", 0.96),
    ("creatinine_mg_dl", "0.9", 0.95),
    ("bilirubin_mg_dl", "0.8", 0.72),
    ("gfr", "58", 0.68),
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


def _mock(default_kind):
    return {"doc_type": default_kind, "fields": list(MOCK_FIELDS), "source": "mock"}


def analyse_pdf(file_bytes, default_kind="lab_report"):
    """Extract + classify a PDF.

    Returns ``{"doc_type", "fields": [(key, value, confidence)], "source",
    "raw_text"}``. Always returns a usable result (falls back to mock).
    """
    raw_text = extract_pdf_text(file_bytes)

    phi_enabled = (
        os.environ.get("RECORDS_AI_PHI_PROCESSING_ENABLED", "").strip().lower() == "true"
    )
    hf_token = os.environ.get("HF_TOKEN", "").strip()

    if not raw_text:
        result = _mock(default_kind)
        result["raw_text"] = ""
        return result
    if not phi_enabled:
        logger.info(
            "RECORDS_AI_PHI_PROCESSING_ENABLED not set — using mock extraction "
            "instead of sending document text to Hugging Face."
        )
        result = _mock(default_kind)
        result["raw_text"] = raw_text
        return result
    if not hf_token:
        logger.warning("HF_TOKEN not configured — using mock extraction.")
        result = _mock(default_kind)
        result["raw_text"] = raw_text
        return result

    try:
        from huggingface_hub import InferenceClient

        client = InferenceClient(token=hf_token)
        context = raw_text[:4000]

        # 1. Document-type classification.
        doc_type = default_kind
        try:
            cls = client.zero_shot_classification(
                context, DOC_TYPE_LABELS, model=CLASSIFY_MODEL
            )
            if cls:
                top = cls[0]
                doc_type = getattr(top, "label", None) or top["label"]
        except Exception as exc:
            logger.warning("HF zero-shot classification failed: %s", exc)

        # 2. Extractive QA for key values.
        fields = []
        for key, question in QA_FIELDS:
            try:
                ans = client.question_answering(
                    question=question, context=context, model=QA_MODEL
                )
                value = getattr(ans, "answer", None) or ans.get("answer", "")
                score = getattr(ans, "score", None)
                if score is None:
                    score = ans.get("score", 0.0)
                value = (value or "").strip()
                if value:
                    fields.append((key, value[:512], round(float(score), 2)))
            except Exception as exc:
                logger.warning("HF QA failed for %s: %s", key, exc)

        if not fields:
            result = _mock(default_kind)
            result["raw_text"] = raw_text
            return result

        return {
            "doc_type": doc_type,
            "fields": fields,
            "source": "huggingface",
            "raw_text": raw_text,
        }
    except Exception as exc:
        logger.warning("Hugging Face inference unavailable: %s — using mock.", exc)
        result = _mock(default_kind)
        result["raw_text"] = raw_text
        return result

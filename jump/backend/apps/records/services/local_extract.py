"""Local-first, on-device medical field extraction.

Security model: patient data does NOT leave the server. Text is parsed with
deterministic regex patterns (instant, reliable) and, when available, an
on-device Hugging Face biomedical NER model (``transformers`` + ``torch`` run
the downloaded weights locally — no external API call, no PHI transmitted).

This is the secure default used to read uploaded clinical PDFs. External
services (HF Inference API, Anthropic) are only ever used as an *optional*
augmentation and only when ``RECORDS_AI_PHI_PROCESSING_ENABLED=true``.

Public API:
  * ``extract_fields(text)`` -> list[(field_key, value, confidence)]
  * ``extract_structured(text)`` -> dict shaped like the patient-file schema
  * ``ner_entities(text)`` -> {"medications": [...], "diagnoses": [...]} (best effort)
"""

from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)


# ── Demographics ─────────────────────────────────────────────────────────────
# Only emit a value when it is explicitly labelled in the source text. We never
# guess a name/ID from unlabelled text, to avoid fabricating identifiers.

_NAME_RE = re.compile(
    r"(?:patient\s*name|patient|name)[ \t]*[:\-][ \t]*([A-Z][A-Za-z.''\-]+(?:[ \t]+[A-Z][A-Za-z.''\-]+){0,4})",
    re.IGNORECASE,
)
_NID_RE = re.compile(
    r"(?:national\s*id|nid|national\s*number|id\s*(?:no\.?|number))\s*[:\-]?\s*(\d{8,12})",
    re.IGNORECASE,
)
_DOB_RE = re.compile(
    r"(?:date\s*of\s*birth|d\.?o\.?b\.?|birth\s*date)\s*[:\-]?\s*"
    r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})",
    re.IGNORECASE,
)
_SEX_RE = re.compile(r"(?:sex|gender)\s*[:\-]?\s*(male|female|m|f)\b", re.IGNORECASE)
_BLOOD_RE = re.compile(
    r"(?:blood\s*(?:group|type)|abo)\s*[:\-]?\s*\b(AB|A|B|O)\s*(\+|\-|pos(?:itive)?|neg(?:ative)?)",
    re.IGNORECASE,
)


# ── Lab values ───────────────────────────────────────────────────────────────
# Each entry: field_key -> (label_alternation, expected_unit_hint)
# The number is captured after the label, allowing intervening unit/colon noise.
_LAB_PATTERNS: dict[str, str] = {
    "creatinine_mg_dl": r"\b(?:creatinine|cr)\b[^0-9\n]{0,18}(\d+\.?\d*)",
    "urea_mg_dl": r"\b(?:urea|bun|blood\s*urea\s*nitrogen)\b[^0-9\n]{0,18}(\d+\.?\d*)",
    "gfr": r"\b(?:e?gfr|glomerular\s*filtration\s*rate)\b[^0-9\n]{0,18}(\d+\.?\d*)",
    "hemoglobin_g_dl": r"\b(?:h[ae]moglobin|hgb|hb)\b[^0-9\n]{0,18}(\d+\.?\d*)",
    "hematocrit_pct": r"\b(?:h[ae]matocrit|hct)\b[^0-9\n]{0,18}(\d+\.?\d*)",
    "wbc_k_ul": r"\b(?:wbc|white\s*(?:blood\s*)?cells?|leu[ck]ocytes?)\b[^0-9\n]{0,18}(\d+\.?\d*)",
    "platelets_k_ul": r"\b(?:platelets?|plt)\b[^0-9\n]{0,18}(\d+\.?\d*)",
    "sodium_meq_l": r"\b(?:sodium|na\+?)\b[^0-9\n]{0,18}(\d{2,3}\.?\d*)",
    "potassium_meq_l": r"\b(?:potassium|k\+?)\b[^0-9\n]{0,18}(\d\.?\d*)",
    "alt_iu_l": r"\b(?:alt|sgpt|alanine\s*(?:amino)?transferase)\b[^0-9\n]{0,18}(\d+\.?\d*)",
    "ast_iu_l": r"\b(?:ast|sgot|aspartate\s*(?:amino)?transferase)\b[^0-9\n]{0,18}(\d+\.?\d*)",
    "bilirubin_mg_dl": r"\b(?:total\s*)?bilirubin\b[^0-9\n]{0,18}(\d+\.?\d*)",
    "albumin_g_dl": r"\balbumin\b[^0-9\n]{0,18}(\d+\.?\d*)",
    "hba1c_pct": r"\b(?:hba1c|glycated\s*h[ae]moglobin|a1c)\b[^0-9\n]{0,18}(\d+\.?\d*)",
    "ejection_fraction_pct": r"\b(?:ejection\s*fraction|lvef|ef)\b[^0-9\n]{0,18}(\d{1,3}\.?\d*)",
    "inr": r"\b(?:inr|international\s*normali[sz]ed\s*ratio)\b[^0-9\n]{0,18}(\d+\.?\d*)",
}


def _clean(text: str) -> str:
    return re.sub(r"[ \t]+", " ", (text or "")).strip()


def extract_fields(text: str) -> list[tuple[str, str, float]]:
    """Return a list of (field_key, value, confidence) found in the raw text.

    Fully deterministic and local. Returns [] if nothing recognisable is found
    (the caller should treat an empty list as "could not read", never as fake
    data).
    """
    text = _clean(text)
    if not text:
        return []

    fields: list[tuple[str, str, float]] = []

    m = _NAME_RE.search(text)
    if m:
        fields.append(("patient_name", m.group(1).strip(), 0.82))
    m = _NID_RE.search(text)
    if m:
        fields.append(("national_id", m.group(1).strip(), 0.95))
    m = _DOB_RE.search(text)
    if m:
        fields.append(("date_of_birth", m.group(1).strip(), 0.88))
    m = _SEX_RE.search(text)
    if m:
        v = m.group(1).strip().lower()
        fields.append(("sex", "M" if v in ("m", "male") else "F", 0.9))
    m = _BLOOD_RE.search(text)
    if m:
        sign = m.group(2).strip().lower()
        sign = "+" if sign.startswith("p") or sign == "+" else "-"
        fields.append(("blood_type", f"{m.group(1).upper()}{sign}", 0.93))

    low = text.lower()
    for key, pattern in _LAB_PATTERNS.items():
        m = re.search(pattern, low, re.IGNORECASE)
        if m and m.group(1):
            fields.append((key, m.group(1), 0.9))

    return fields


# ── Optional on-device biomedical NER ────────────────────────────────────────
# Loaded lazily and cached. Pure on-device inference (no network at request
# time once weights are cached). Any failure degrades silently to regex-only.

_NER_PIPE = None
_NER_FAILED = False
_NER_MODEL = "d4data/biomedical-ner-all"


def _get_ner():
    global _NER_PIPE, _NER_FAILED
    if _NER_PIPE is not None or _NER_FAILED:
        return _NER_PIPE
    try:
        from transformers import (
            AutoModelForTokenClassification,
            AutoTokenizer,
            pipeline,
        )

        tok = AutoTokenizer.from_pretrained(_NER_MODEL)
        mdl = AutoModelForTokenClassification.from_pretrained(_NER_MODEL)
        _NER_PIPE = pipeline(
            "ner", model=mdl, tokenizer=tok, aggregation_strategy="simple"
        )
        logger.info("Local biomedical NER model loaded: %s", _NER_MODEL)
    except Exception as exc:  # missing weights / OOM / offline — fall back to regex
        _NER_FAILED = True
        logger.warning("Local NER unavailable (%s) — using regex extraction only.", exc)
    return _NER_PIPE


def ner_entities(text: str) -> dict[str, list[str]]:
    """Best-effort on-device extraction of medications and diagnoses.

    Returns {"medications": [...], "diagnoses": [...]}. Empty lists when the
    model is unavailable. Never raises.
    """
    out: dict[str, list[str]] = {"medications": [], "diagnoses": []}
    text = _clean(text)
    if not text:
        return out
    pipe = _get_ner()
    if pipe is None:
        return out
    try:
        ents = pipe(text[:4000])
    except Exception as exc:
        logger.warning("NER inference failed: %s", exc)
        return out

    seen_med, seen_dx = set(), set()
    for e in ents:
        group = str(e.get("entity_group") or "").upper()
        word = _clean(str(e.get("word") or "")).strip(" ,.;:")
        if not word or len(word) < 3 or float(e.get("score") or 0) < 0.5:
            continue
        if any(k in group for k in ("MEDICATION", "DRUG")):
            k = word.lower()
            if k not in seen_med:
                seen_med.add(k)
                out["medications"].append(word)
        elif any(k in group for k in ("DISEASE", "DIAGNOS", "SIGN", "SYMPTOM")):
            k = word.lower()
            if k not in seen_dx:
                seen_dx.add(k)
                out["diagnoses"].append(word)
    return out


def extract_structured(text: str) -> dict[str, Any]:
    """Build a structured dict shaped like the patient-file schema using only
    on-device extraction. Used as a secure fallback when external AI is off.
    """
    fields = dict((k, (v, c)) for k, v, c in extract_fields(text))
    demo = {
        "full_name": fields.get("patient_name", ("", 0))[0] or "",
        "national_id": fields.get("national_id", ("", 0))[0] or "",
        "dob": fields.get("date_of_birth", ("", 0))[0] or None,
        "blood_type": fields.get("blood_type", ("", 0))[0] or None,
        "sex": fields.get("sex", ("", 0))[0] or None,
    }
    lab_keys = set(_LAB_PATTERNS.keys())
    lab_results = [
        {"test": k, "value": v, "unit": "", "date": None, "flag": "normal"}
        for k, (v, _c) in fields.items()
        if k in lab_keys
    ]
    ents = ner_entities(text)
    return {
        "demographics": demo,
        "diagnoses": [{"title": d, "date": None, "icd_hint": ""} for d in ents["diagnoses"]],
        "medications": [{"name": m, "dose": "", "frequency": ""} for m in ents["medications"]],
        "allergies": [],
        "lab_results": lab_results,
        "imaging_findings": [],
        "surgeries": [],
        "medical_alerts": [],
    }

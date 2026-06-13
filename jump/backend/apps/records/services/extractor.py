"""Regex-based structured field extractor for kidney and liver ultrasound reports.

Extracts up to 22 fields from raw OCR text. Each field returns a dict with
'value' and 'confidence' (heuristic 0.0–1.0 based on regex match quality).
"""

from __future__ import annotations

import re
from typing import Any


# ── Kidney fields ────────────────────────────────────────────────────────────

KIDNEY_PATTERNS = {
    "kidney_length_cm": r"(?:kidney\s+length|renal\s+length)[:\s]+(\d+\.?\d*)\s*cm",
    "cortical_thickness_mm": r"cortical\s+thickness[:\s]+(\d+\.?\d*)\s*mm",
    "parenchymal_thickness_mm": r"parenchymal\s+thickness[:\s]+(\d+\.?\d*)\s*mm",
    "echogenicity_grade": r"echogenicity\s+grade[:\s]*([0-3])|grade\s+([0-3])\s+echogenicity",
    "resistive_index": r"(?:resistive\s+index|(?<!\w)RI(?!\w))[:\s]+(0\.\d+)",
    "hydronephrosis_grade": r"(?:grade\s+)?(I{1,3}V?|[1-4])\s*(?:hydronephrosis|hydroureteronephrosis)|hydronephrosis[:\s]+(?:grade\s+)?(I{1,3}V?|[1-4])",
    "cysts_present": r"(?:simple|complex|bosniak)[- ]cyst|renal\s+cyst",
    "calculi_present": r"(?:renal\s+calcul|nephrolithiasis|kidney\s+stone|echogenic\s+focus)",
    "hydronephrosis_present": r"hydronephrosis|collecting\s+system\s+dilat",
}

# ── Liver fields ──────────────────────────────────────────────────────────────

LIVER_PATTERNS = {
    "steatosis_grade": r"(?:hepatic\s+)?steatosis\s+grade[:\s]*([0-3])|grade\s+([0-3])\s+(?:hepatic\s+)?steatosis",
    "portal_vein_diameter_mm": r"portal\s+vein\s+(?:diameter[:\s]+)?(\d+\.?\d*)\s*mm",
    "portal_vein_velocity_cms": r"portal\s+vein\s+velocity[:\s]+(\d+\.?\d*)\s*cm",
    "liver_size_cm": r"(?:liver\s+size|hepatic\s+(?:length|span))[:\s]+(\d+\.?\d*)\s*cm",
    "ascites_present": r"ascites|free\s+(?:peritoneal\s+)?fluid|perihepatic\s+fluid",
    "increased_echogenicity": r"(?:diffusely\s+)?(?:increased|hyperechoi?c|echogenic)\s+(?:liver|hepatic)\s+echogenicity|hepatic\s+echogenicity\s+(?:is\s+)?(?:increased|elevated)",
    "cirrhosis_features": r"cirrhosis|hepatic\s+fibrosis|irregular\s+liver\s+surface|nodular\s+liver",
    "splenomegaly": r"splenomegaly|enlarged\s+spleen|spleen[:\s]+\d+\.?\d*\s*cm\s+(?:\(|—|-)?\s*(?:enlarged|increased)",
    "gallbladder_normal": r"gallbladder[:\s]+(?:normal|unremarkable|no\s+stones|no\s+pathology)",
}

BOOLEAN_KIDNEY_FIELDS = {"cysts_present", "calculi_present", "hydronephrosis_present"}
BOOLEAN_LIVER_FIELDS = {
    "ascites_present", "increased_echogenicity", "cirrhosis_features",
    "splenomegaly", "gallbladder_normal",
}


def _first_group(*groups) -> str | None:
    """Return first non-None match group."""
    for g in groups:
        if g is not None:
            return g.strip()
    return None


def _extract(patterns: dict[str, str], booleans: set[str], text: str) -> dict[str, dict[str, Any]]:
    text_lower = text.lower()
    results: dict[str, dict[str, Any]] = {}
    for field, pattern in patterns.items():
        m = re.search(pattern, text_lower, re.IGNORECASE)
        if field in booleans:
            results[field] = {
                "value": "true" if m else "false",
                "confidence": 0.88 if m else 0.75,
            }
        elif m:
            val = (
                _first_group(*m.groups())
                if m.lastindex and m.lastindex > 1
                else (m.group(1) if m.lastindex else None)
            )
            if val:
                results[field] = {"value": val, "confidence": 0.90}
    return results


def extract_kidney_fields(text: str) -> dict[str, dict[str, Any]]:
    return _extract(KIDNEY_PATTERNS, BOOLEAN_KIDNEY_FIELDS, text)


def extract_liver_fields(text: str) -> dict[str, dict[str, Any]]:
    return _extract(LIVER_PATTERNS, BOOLEAN_LIVER_FIELDS, text)


def detect_organ_focus(text: str) -> str:
    """Guess whether a report is about kidney or liver from its text."""
    text_lower = text.lower()
    kidney_score = sum(1 for kw in (
        "kidney", "renal", "cortex", "cortical", "glomerular", "nephro",
        "ureter", "collecting system", "resistive index",
    ) if kw in text_lower)
    liver_score = sum(1 for kw in (
        "liver", "hepatic", "portal vein", "steatosis", "cirrhosis",
        "hepatocellular", "gallbladder", "bilirubin", "spleen",
    ) if kw in text_lower)
    if kidney_score > liver_score:
        return "kidney"
    if liver_score > kidney_score:
        return "liver"
    return "other"


def extract_all_fields(text: str, organ: str = "other") -> dict[str, dict]:
    """Run the right extractor based on organ type."""
    # Never fabricate fields (including "false" booleans) from empty text —
    # that would make every unreadable document produce an identical set.
    if not text or not text.strip():
        return {}
    if organ == "kidney":
        return extract_kidney_fields(text)
    if organ == "liver":
        return extract_liver_fields(text)
    return {**extract_kidney_fields(text), **extract_liver_fields(text)}

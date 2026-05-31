"""Graft-health scoring engine (KIDNEY + LIVER only).

Turns a patient's :class:`TransplantProfile` into a 0–100 graft-health score
with a clinical status band and a list of human-readable factor explanations.
Pure functions — no DB writes — so the view layer can call it on demand.

The scoring is heuristic and demo-oriented, not a validated clinical tool.
It is deliberately transparent: every deduction is reported as a factor so the
UI can show *why* a graft is flagged.
"""
from __future__ import annotations

from datetime import date


def _band(score: int) -> tuple[str, str]:
    """Return (status_key, label) for a numeric score."""
    if score >= 85:
        return "excellent", "Excellent function"
    if score >= 70:
        return "good", "Good function"
    if score >= 50:
        return "monitor", "Monitor — mild dysfunction"
    if score >= 30:
        return "at_risk", "At risk — significant dysfunction"
    return "critical", "Critical — possible graft failure"


def _factor(label, impact, detail):
    return {"label": label, "impact": impact, "detail": detail}


def _score_kidney(p) -> tuple[int, list]:
    score = 100
    factors = []

    egfr = p.current_egfr
    if egfr is not None:
        if egfr < 20:
            score -= 45
            factors.append(_factor("eGFR critically low", -45, f"eGFR {egfr} mL/min/1.73m²"))
        elif egfr < 30:
            score -= 30
            factors.append(_factor("eGFR low", -30, f"eGFR {egfr} mL/min/1.73m²"))
        elif egfr < 45:
            score -= 15
            factors.append(_factor("eGFR reduced", -15, f"eGFR {egfr} mL/min/1.73m²"))
        elif egfr < 60:
            score -= 7
            factors.append(_factor("eGFR mildly reduced", -7, f"eGFR {egfr} mL/min/1.73m²"))
        else:
            factors.append(_factor("eGFR preserved", 0, f"eGFR {egfr} mL/min/1.73m²"))

    # Creatinine rise vs baseline (rejection / dysfunction signal).
    if p.current_creatinine is not None and p.baseline_creatinine:
        ratio = p.current_creatinine / p.baseline_creatinine
        if ratio >= 2.0:
            score -= 20
            factors.append(_factor("Creatinine doubled from baseline", -20,
                                   f"{p.current_creatinine} vs {p.baseline_creatinine} mg/dL"))
        elif ratio >= 1.5:
            score -= 10
            factors.append(_factor("Creatinine rising", -10,
                                   f"{p.current_creatinine} vs {p.baseline_creatinine} mg/dL"))
    return score, factors


def _score_liver(p) -> tuple[int, list]:
    score = 100
    factors = []

    if p.current_bilirubin is not None:
        b = p.current_bilirubin
        if b >= 5:
            score -= 35
            factors.append(_factor("Bilirubin high", -35, f"Total bilirubin {b} mg/dL"))
        elif b >= 2:
            score -= 18
            factors.append(_factor("Bilirubin elevated", -18, f"Total bilirubin {b} mg/dL"))
        else:
            factors.append(_factor("Bilirubin normal", 0, f"Total bilirubin {b} mg/dL"))

    if p.current_alt is not None and p.current_alt >= 100:
        score -= 15
        factors.append(_factor("ALT elevated", -15, f"ALT {p.current_alt} U/L"))
    if p.current_inr is not None and p.current_inr >= 1.5:
        score -= 15
        factors.append(_factor("INR prolonged (synthetic dysfunction)", -15, f"INR {p.current_inr}"))
    if p.current_albumin is not None and p.current_albumin < 3.0:
        score -= 10
        factors.append(_factor("Albumin low", -10, f"Albumin {p.current_albumin} g/dL"))
    return score, factors


def _shared_factors(p, score: int) -> tuple[int, list]:
    factors = []
    # Rejection episodes.
    if p.rejection_episodes:
        delta = -8 * min(p.rejection_episodes, 3)
        score += delta
        factors.append(_factor("Prior rejection episodes", delta,
                               f"{p.rejection_episodes} documented episode(s)"))
    # Tacrolimus out of therapeutic range (5–10 ng/mL typical maintenance).
    tac = p.tacrolimus_level
    if tac is not None:
        if tac < 4:
            score -= 8
            factors.append(_factor("Tacrolimus sub-therapeutic", -8, f"{tac} ng/mL"))
        elif tac > 12:
            score -= 6
            factors.append(_factor("Tacrolimus supra-therapeutic", -6, f"{tac} ng/mL"))
    return score, factors


def score_graft(profile) -> dict:
    """Compute a graft-health report for a TransplantProfile.

    Returns a JSON-serialisable dict: organ, score (0–100), status, label,
    factors[], and metadata (transplant_date, years_since_transplant,
    last_labs_at, has_recent_labs).
    """
    if profile.organ == "kidney":
        score, factors = _score_kidney(profile)
    else:
        score, factors = _score_liver(profile)

    score, shared = _shared_factors(profile, score)
    factors.extend(shared)

    score = max(0, min(100, score))
    status, label = _band(score)

    years = None
    if profile.transplant_date:
        years = round((date.today() - profile.transplant_date).days / 365.25, 1)

    return {
        "organ": profile.organ,
        "score": score,
        "status": status,
        "label": label,
        "factors": factors,
        "transplant_date": profile.transplant_date.isoformat() if profile.transplant_date else None,
        "years_since_transplant": years,
        "donor_source": profile.donor_source,
        "rejection_episodes": profile.rejection_episodes,
        "last_labs_at": profile.last_labs_at.isoformat() if profile.last_labs_at else None,
        "has_recent_labs": profile.last_labs_at is not None,
    }

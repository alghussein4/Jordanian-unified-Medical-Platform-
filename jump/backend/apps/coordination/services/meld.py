"""
MELD-Na and PELD scoring for liver allocation.

Adult recipients (≥ 12 years) → MELD-Na (range 6–40).
Paediatric recipients (< 12)  → PELD.

Status 1A (fulminant liver failure with imminent death) overrides the
calculated score to top priority (treated as score 40 + status bit).

Approved exception points (e.g. for hepatocellular carcinoma) are
additive on top of the lab-MELD up to a clinical cap.

References
----------
* Published liver allocation policy (current as of 2024). The MELD 3.0
  update is intentionally NOT used here — clinicians review/calibrate
  one organ system at a time, and the MELD-Na 2016 formula remains
  the validated baseline.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Optional


MELD_MAX = 40
MELD_MIN = 6
MELD_NA_THRESHOLD = 11   # Sodium correction only applies above this MELD.

# Liver allocation values reported by `compute_liver_priority` are
# normalised to a 0–100 scale so they line up with the kidney scorer
# in the UI. MELD 40 → 100; MELD 6 → 0.
_MELD_DISPLAY_SPAN = MELD_MAX - MELD_MIN


@dataclass
class MeldResult:
    meld: int                 # final integer MELD-Na (6–40)
    meld_raw: float           # un-rounded value pre-cap
    meld_pre_sodium: int      # classic MELD without sodium correction
    components: dict
    missing_fields: list[str]
    on_dialysis: bool


def _floor(value: float, minimum: float = 1.0) -> float:
    """Clamp a lab value to a clinical floor (rule: values < 1.0 → 1.0)."""
    return max(value, minimum)


def compute_meld_na(
    *,
    bilirubin: Optional[float],     # mg/dL
    inr: Optional[float],
    creatinine: Optional[float],    # mg/dL
    sodium: Optional[float],        # mEq/L
    on_dialysis: bool = False,
) -> MeldResult:
    """
    MELD-Na (2016 sodium-adjusted formula):

      MELD = round(
          3.78 × ln(bilirubin)
        + 11.2 × ln(INR)
        + 9.57 × ln(creatinine)
        + 6.43
      )

    Rules:
      • bilirubin, INR, creatinine floored at 1.0
      • creatinine capped at 4.0 (also forced to 4.0 if on dialysis ≥ 2× in 7d)
      • sodium clamped to [125, 137]
      • Final MELD bounded to [6, 40]
      • Sodium correction applies only when MELD > 11:
            MELD_Na = MELD + 1.32 × (137 − Na) − 0.033 × MELD × (137 − Na)
    """
    missing: list[str] = []
    for name, val in (
        ("bilirubin", bilirubin),
        ("inr", inr),
        ("creatinine", creatinine),
    ):
        if val is None:
            missing.append(name)

    # Use clinical floors for any missing labs so we can still produce a
    # baseline number — but flag the missing fields for the UI.
    b = _floor(bilirubin if bilirubin is not None else 1.0)
    i = _floor(inr if inr is not None else 1.0)
    cr = _floor(creatinine if creatinine is not None else 1.0)
    # Dialysis override per allocation policy.
    if on_dialysis:
        cr = 4.0
    cr = min(cr, 4.0)

    meld_raw = (
        3.78 * math.log(b)
        + 11.2 * math.log(i)
        + 9.57 * math.log(cr)
        + 6.43
    )
    meld_pre_round = max(meld_raw, MELD_MIN)
    meld_pre_round = min(meld_pre_round, MELD_MAX)
    meld_pre_sodium = int(round(meld_pre_round))

    components = {
        "bilirubin_term": round(3.78 * math.log(b), 3),
        "inr_term": round(11.2 * math.log(i), 3),
        "creatinine_term": round(9.57 * math.log(cr), 3),
        "intercept": 6.43,
    }

    meld_final = meld_pre_sodium

    if meld_pre_sodium > MELD_NA_THRESHOLD:
        if sodium is None:
            missing.append("sodium")
            na = 137.0  # no correction if Na is missing
        else:
            na = max(125.0, min(137.0, sodium))
        delta = 137.0 - na
        adj = 1.32 * delta - 0.033 * meld_pre_sodium * delta
        meld_with_na = meld_pre_sodium + adj
        components["sodium_correction"] = round(adj, 3)
        meld_final = int(round(max(MELD_MIN, min(MELD_MAX, meld_with_na))))
    else:
        components["sodium_correction"] = 0.0

    return MeldResult(
        meld=meld_final,
        meld_raw=round(meld_raw, 3),
        meld_pre_sodium=meld_pre_sodium,
        components=components,
        missing_fields=missing,
        on_dialysis=on_dialysis,
    )


# ──────────────────────────────────────────────────────────────────────
# PELD — paediatric (< 12 years)
# ──────────────────────────────────────────────────────────────────────

@dataclass
class PeldResult:
    peld: int
    raw: float
    components: dict
    missing_fields: list[str]


def _age_in_years(dob: date, reference: Optional[date] = None) -> float:
    ref = reference or date.today()
    days = (ref - dob).days
    return max(0.0, days / 365.25)


def compute_peld(
    *,
    bilirubin: Optional[float],
    inr: Optional[float],
    albumin: Optional[float],
    dob: Optional[date],
    growth_failure: bool = False,
    reference_date: Optional[date] = None,
) -> PeldResult:
    """
    PELD (Paediatric End-Stage Liver Disease):

      PELD = round(
          4.80 × ln(bilirubin)
        + 18.57 × ln(INR)
        − 6.87 × ln(albumin)
        + 4.36 × I(age < 1)
        + 6.67 × I(growth_failure)
      )

    Floors: bilirubin, INR, albumin clamped to 1.0.
    """
    missing: list[str] = []
    for name, v in (("bilirubin", bilirubin), ("inr", inr), ("albumin", albumin)):
        if v is None:
            missing.append(name)
    if dob is None:
        missing.append("dob")

    b = _floor(bilirubin if bilirubin is not None else 1.0)
    i = _floor(inr if inr is not None else 1.0)
    a = _floor(albumin if albumin is not None else 1.0)
    age = _age_in_years(dob, reference_date) if dob else 5.0
    age_lt_1 = 1 if age < 1 else 0
    gf = 1 if growth_failure else 0

    raw = (
        4.80 * math.log(b)
        + 18.57 * math.log(i)
        - 6.87 * math.log(a)
        + 4.36 * age_lt_1
        + 6.67 * gf
    )
    peld_int = max(MELD_MIN, min(MELD_MAX, int(round(raw))))

    return PeldResult(
        peld=peld_int,
        raw=round(raw, 3),
        components={
            "bilirubin_term": round(4.80 * math.log(b), 3),
            "inr_term": round(18.57 * math.log(i), 3),
            "albumin_term": round(-6.87 * math.log(a), 3),
            "age_under_1": 4.36 * age_lt_1,
            "growth_failure": 6.67 * gf,
        },
        missing_fields=missing,
    )


# ──────────────────────────────────────────────────────────────────────
# Combined liver priority (handles status 1A, exception points, age)
# ──────────────────────────────────────────────────────────────────────

def compute_liver_priority(
    *,
    dob: Optional[date],
    bilirubin: Optional[float],
    inr: Optional[float],
    creatinine: Optional[float],
    sodium: Optional[float],
    albumin: Optional[float],
    on_dialysis: bool,
    status_1a: bool,
    hcc_exception_points: Optional[int],
    abo_compatible: bool,
    reference_date: Optional[date] = None,
) -> dict:
    """
    Produce a single normalised liver-priority score (0–100, higher =
    higher priority) along with the underlying MELD/PELD breakdown.

    Order of overrides:
      1. ABO incompatible → score 0 with explicit reason.
      2. Status 1A → score 100 (top priority).
      3. Adult (≥ 12y) → MELD-Na + HCC exception (capped at 40).
      4. Paediatric (< 12y) → PELD + HCC exception (capped at 40).
    """
    if not abo_compatible:
        return {
            "score": 0.0,
            "abo_compatible": False,
            "reason": "ABO incompatible — recipient cannot accept this organ.",
        }

    if status_1a:
        return {
            "score": 100.0,
            "abo_compatible": True,
            "tier": "status_1a",
            "raw_priority": MELD_MAX,
            "reason": "Status 1A — fulminant liver failure, automatic top priority.",
            "components": {"status_1a_override": True},
        }

    age = _age_in_years(dob, reference_date) if dob else 18.0
    is_paediatric = age < 12

    if is_paediatric:
        peld = compute_peld(
            bilirubin=bilirubin,
            inr=inr,
            albumin=albumin,
            dob=dob,
            reference_date=reference_date,
        )
        base = peld.peld
        with_exception = min(MELD_MAX, base + (hcc_exception_points or 0))
        normalised = ((with_exception - MELD_MIN) / _MELD_DISPLAY_SPAN) * 100.0
        return {
            "score": round(max(0.0, min(100.0, normalised)), 2),
            "abo_compatible": True,
            "tier": "peld",
            "raw_priority": with_exception,
            "peld": base,
            "peld_components": peld.components,
            "exception_points": hcc_exception_points or 0,
            "missing_fields": peld.missing_fields,
        }

    meld = compute_meld_na(
        bilirubin=bilirubin,
        inr=inr,
        creatinine=creatinine,
        sodium=sodium,
        on_dialysis=on_dialysis,
    )
    base = meld.meld
    with_exception = min(MELD_MAX, base + (hcc_exception_points or 0))
    normalised = ((with_exception - MELD_MIN) / _MELD_DISPLAY_SPAN) * 100.0
    return {
        "score": round(max(0.0, min(100.0, normalised)), 2),
        "abo_compatible": True,
        "tier": "meld_na",
        "raw_priority": with_exception,
        "meld_na": base,
        "meld_pre_sodium": meld.meld_pre_sodium,
        "meld_components": meld.components,
        "exception_points": hcc_exception_points or 0,
        "on_dialysis": meld.on_dialysis,
        "missing_fields": meld.missing_fields,
    }

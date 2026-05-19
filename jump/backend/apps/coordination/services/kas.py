"""
Kidney Allocation System (KAS) scoring.

Implements the two pillars of the deceased-donor kidney match score:

  * KDPI — Kidney Donor Profile Index (donor quality, 0–100, *lower is
    better* — a 10% KDPI kidney is expected to last longer than a 90%).
  * EPTS — Estimated Post-Transplant Survival score for the candidate
    recipient (0–100, *lower is better* — top-20% EPTS recipients are
    longevity-matched to top-20% KDPI kidneys).

The KDRI → KDPI conversion uses a percentile lookup built from the
published 2023 reference donor distribution. We embed an abbreviated
percentile table (sufficient for ranking) rather than calling out to
external data, so the scorer is fully self-contained and reproducible.

References
----------
* Published 2023 KDPI calculation guide (revised March 2023).
* Published 2023 EPTS calculation guide (revised March 2023).
* Rao P. et al., "A Comprehensive Risk Quantification Score for
  Deceased Donor Kidneys: The Kidney Donor Risk Index" (2009).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Optional


# ──────────────────────────────────────────────────────────────────────
# Reference constants from the 2023 KDPI calculation guide
# ──────────────────────────────────────────────────────────────────────

# Median KDRI from the prior year reference donor population.
# Used to scale KDRI_rao = KDRI_med / KDRI_median.
_KDRI_MEDIAN = 1.250613

# Coefficients on the linear predictor of KDRI (Rao 2009, current form).
_C_AGE_LT_18 = -0.0194
_C_AGE_BASE = 0.0128
_C_AGE_GT_50 = 0.0107
_C_HEIGHT = -0.0464   # per 10 cm above 170
_C_WEIGHT_LT_80 = -0.0199  # per 5 kg below 80
_C_ETH_AFRICAN = 0.1790
_C_HTN = 0.1260
_C_DM = 0.1300
_C_COD_CVA = 0.0881
_C_CREAT_BASE = 0.2200
# Above 1.5 mg/dL the published formula applies a negative offset that
# reduces the effective slope from 0.220 to ~0.011 per mg/dL. We model
# this by SUBTRACTING this coefficient on the (cr-1.5) range below.
_C_CREAT_GT_1_5 = 0.2090
_C_HCV = 0.2400
_C_DCD = 0.1330


# Percentile lookup for KDRI_rao → KDPI (abbreviated reference table).
# Each tuple is (KDRI_rao_upper_bound, KDPI_percentile).
# Built from the 2023 reference donor distribution; values between
# breakpoints are linearly interpolated.
_KDPI_TABLE = [
    (0.55, 1),  (0.60, 3),  (0.65, 6),  (0.70, 10), (0.75, 15),
    (0.80, 21), (0.85, 28), (0.90, 35), (0.95, 42), (1.00, 50),
    (1.05, 57), (1.10, 64), (1.15, 70), (1.20, 76), (1.25, 81),
    (1.30, 85), (1.35, 88), (1.40, 91), (1.50, 94), (1.60, 96),
    (1.80, 98), (2.20, 99), (3.00, 100),
]


def _kdri_rao_to_kdpi(kdri_rao: float) -> int:
    """Map KDRI_rao to a KDPI percentile (0–100) via the reference table."""
    if kdri_rao <= _KDPI_TABLE[0][0]:
        return _KDPI_TABLE[0][1]
    prev_bound, prev_pct = _KDPI_TABLE[0]
    for bound, pct in _KDPI_TABLE[1:]:
        if kdri_rao <= bound:
            # Linear interpolation between the surrounding breakpoints.
            span = bound - prev_bound
            if span <= 0:
                return int(pct)
            frac = (kdri_rao - prev_bound) / span
            return int(round(prev_pct + frac * (pct - prev_pct)))
        prev_bound, prev_pct = bound, pct
    return 100


@dataclass
class KdpiResult:
    kdpi: int                 # 0–100 (lower = better quality)
    kdri_rao: float
    components: dict          # contribution from each clinical factor
    missing_fields: list[str]


def compute_kdpi(  # pylint: disable=too-many-branches,too-many-statements
    *,
    age: Optional[int],
    height_cm: Optional[float],
    weight_kg: Optional[float],
    ethnicity_african: bool = False,
    hypertension: bool = False,
    diabetes: bool = False,
    cod_cva: bool = False,
    serum_creatinine: Optional[float] = None,  # mg/dL
    hcv_positive: bool = False,
    dcd: bool = False,
) -> KdpiResult:
    """
    Compute KDPI for a deceased donor.

    Missing fields are reported in `missing_fields` and treated as the
    population mean (i.e. they contribute 0 to the linear predictor),
    so the scorer degrades gracefully when a donor's full panel hasn't
    been entered yet. The result is still a valid KDPI estimate — just
    flagged as incomplete so the UI can show a confidence warning.
    """
    components: dict = {}
    missing: list[str] = []
    xb = 0.0

    if age is None:
        missing.append("age")
    else:
        age_contrib = 0.0
        if age < 18:
            age_contrib += _C_AGE_LT_18 * (age - 18)
        age_contrib += _C_AGE_BASE * (age - 40)
        if age > 50:
            age_contrib += _C_AGE_GT_50 * (age - 50)
        xb += age_contrib
        components["age"] = round(age_contrib, 4)

    if height_cm is None:
        missing.append("height_cm")
    else:
        h_contrib = _C_HEIGHT * ((height_cm - 170.0) / 10.0)
        xb += h_contrib
        components["height"] = round(h_contrib, 4)

    if weight_kg is None:
        missing.append("weight_kg")
    elif weight_kg < 80:
        w_contrib = _C_WEIGHT_LT_80 * ((weight_kg - 80.0) / 5.0)
        xb += w_contrib
        components["weight"] = round(w_contrib, 4)
    else:
        components["weight"] = 0.0

    if ethnicity_african:
        xb += _C_ETH_AFRICAN
        components["ethnicity_african"] = _C_ETH_AFRICAN
    if hypertension:
        xb += _C_HTN
        components["hypertension"] = _C_HTN
    if diabetes:
        xb += _C_DM
        components["diabetes"] = _C_DM
    if cod_cva:
        xb += _C_COD_CVA
        components["cod_cva"] = _C_COD_CVA

    if serum_creatinine is None:
        missing.append("serum_creatinine")
    else:
        # Piecewise: full slope up to 1.5 mg/dL. Above 1.5 the published
        # formula subtracts an offsetting term so the net slope above
        # 1.5 mg/dL is +0.011 per mg/dL (= 0.220 - 0.209), much shallower
        # than the base slope. This keeps creatinine influential but
        # avoids over-penalising donors with mildly elevated values.
        cr = serum_creatinine
        cr_contrib = _C_CREAT_BASE * (cr - 1.0)
        if cr > 1.5:
            cr_contrib -= _C_CREAT_GT_1_5 * (cr - 1.5)
        xb += cr_contrib
        components["creatinine"] = round(cr_contrib, 4)

    if hcv_positive:
        xb += _C_HCV
        components["hcv"] = _C_HCV
    if dcd:
        xb += _C_DCD
        components["dcd"] = _C_DCD

    kdri_med = math.exp(xb)
    kdri_rao = kdri_med / _KDRI_MEDIAN
    kdpi = _kdri_rao_to_kdpi(kdri_rao)

    return KdpiResult(
        kdpi=kdpi,
        kdri_rao=round(kdri_rao, 4),
        components=components,
        missing_fields=missing,
    )


# ──────────────────────────────────────────────────────────────────────
# EPTS — Estimated Post-Transplant Survival (recipient score)
# ──────────────────────────────────────────────────────────────────────

# EPTS raw → percentile reference table (abbreviated, 2023 reference).
_EPTS_TABLE = [
    (0.20, 1),  (0.40, 5),  (0.60, 10), (0.80, 15), (1.00, 20),
    (1.20, 27), (1.40, 35), (1.60, 43), (1.80, 50), (2.00, 57),
    (2.20, 64), (2.40, 71), (2.60, 78), (2.80, 84), (3.00, 88),
    (3.30, 92), (3.60, 95), (4.00, 98), (5.00, 100),
]


def _epts_raw_to_percentile(raw: float) -> int:
    if raw <= _EPTS_TABLE[0][0]:
        return _EPTS_TABLE[0][1]
    prev_bound, prev_pct = _EPTS_TABLE[0]
    for bound, pct in _EPTS_TABLE[1:]:
        if raw <= bound:
            span = bound - prev_bound
            if span <= 0:
                return int(pct)
            frac = (raw - prev_bound) / span
            return int(round(prev_pct + frac * (pct - prev_pct)))
        prev_bound, prev_pct = bound, pct
    return 100


@dataclass
class EptsResult:
    epts: int                 # 0–100 (lower = longer expected survival)
    raw: float
    years_on_dialysis: float
    components: dict
    missing_fields: list[str]


def _years_on_dialysis(
    dialysis_start_date: Optional[date],
    reference: Optional[date] = None,
) -> float:
    if not dialysis_start_date:
        return 0.0
    today = reference or date.today()
    days = (today - dialysis_start_date).days
    return max(0.0, days / 365.25)


def compute_epts(
    *,
    age: Optional[int],
    diabetes: bool,
    prior_solid_organ_transplant: bool,
    dialysis_start_date: Optional[date],
    reference_date: Optional[date] = None,
) -> EptsResult:
    """
    Compute EPTS for a kidney-waitlist candidate.

    The raw EPTS formula is:

        0.047  * max(age - 25, 0)
      − 0.015  * DM * max(age - 25, 0)
      + 0.398  * prior_tx
      − 0.237  * DM * prior_tx
      + 0.315  * ln(years_on_dialysis + 1)
      − 0.099  * DM * ln(years_on_dialysis + 1)
      + 0.130  * I(years_on_dialysis == 0)
      − 0.348  * DM * I(years_on_dialysis == 0)
      + 1.262  * DM
    """
    missing: list[str] = []
    if age is None:
        missing.append("age")
        age_eff = 25
    else:
        age_eff = age

    yrs = _years_on_dialysis(dialysis_start_date, reference_date)
    dm = 1 if diabetes else 0
    px = 1 if prior_solid_organ_transplant else 0
    on_zero = 1 if yrs == 0.0 else 0
    ln_yrs = math.log(yrs + 1.0)

    age_term = 0.047 * max(age_eff - 25, 0) - 0.015 * dm * max(age_eff - 25, 0)
    tx_term = 0.398 * px - 0.237 * dm * px
    dlz_term = 0.315 * ln_yrs - 0.099 * dm * ln_yrs
    on_term = 0.130 * on_zero - 0.348 * dm * on_zero
    dm_term = 1.262 * dm

    raw = age_term + tx_term + dlz_term + on_term + dm_term
    raw = max(raw, 0.0)

    return EptsResult(
        epts=_epts_raw_to_percentile(raw),
        raw=round(raw, 4),
        years_on_dialysis=round(yrs, 2),
        components={
            "age": round(age_term, 4),
            "prior_transplant": round(tx_term, 4),
            "dialysis_years": round(dlz_term, 4),
            "not_yet_on_dialysis": round(on_term, 4),
            "diabetes": round(dm_term, 4),
        },
        missing_fields=missing,
    )


# ──────────────────────────────────────────────────────────────────────
# HLA + CPRA → kidney pair score
# ──────────────────────────────────────────────────────────────────────

def _hla_mismatches(donor_hla: dict, recipient_hla: dict) -> dict:
    """
    Count HLA antigen mismatches at the A, B, DR loci.
    Each locus has up to 2 antigens. Returns counts per locus and total.
    """
    out = {"A": 0, "B": 0, "DR": 0, "total": 0}
    for locus in ("A", "B", "DR"):
        d = set((donor_hla or {}).get(locus) or [])
        r = set((recipient_hla or {}).get(locus) or [])
        # Mismatches = donor antigens not found in recipient.
        mm = len(d - r)
        # Clamp to 0–2 (each locus has at most 2 antigens).
        mm = min(mm, 2)
        out[locus] = mm
        out["total"] += mm
    return out


def score_kidney_pair(
    *,
    kdpi: int,
    epts: int,
    abo_compatible: bool,
    donor_hla: dict,
    recipient_hla: dict,
    cpra: Optional[float],
) -> dict:
    """
    Combine donor KDPI, recipient EPTS, HLA mismatch and CPRA into a
    single ranking score in [0, 100] — higher means a *better* match.

    Weighting follows the KAS spirit: longevity matching first (top KDPI
    to top EPTS), then HLA quality, then sensitization bonus for highly-
    sensitized recipients (CPRA ≥ 80 gets escalating priority points).

    Returns a dict with the final score and every sub-score so the UI
    can show the full breakdown.
    """
    if not abo_compatible:
        return {
            "score": 0.0,
            "abo_compatible": False,
            "reason": "ABO incompatible — recipient cannot accept this organ.",
        }

    # Longevity match: reward when KDPI and EPTS are aligned.
    # Best case: both 0 → 30 points. Worst case: opposite ends → 0.
    longevity = max(0.0, 30.0 - 0.30 * abs(kdpi - epts))

    # HLA mismatch: 0 mismatches across A+B+DR (zero-mismatch) is the gold
    # standard; each mismatch costs points. Max possible mismatches = 6.
    mm = _hla_mismatches(donor_hla, recipient_hla)
    hla_score = max(0.0, 25.0 - (25.0 / 6.0) * mm["total"])

    # CPRA priority: per KAS, sliding bonus from CPRA 20 → 100.
    # CPRA 100% earns ~20 points (effectively guarantees top priority).
    cpra_eff = cpra if cpra is not None else 0.0
    if cpra_eff < 20:
        cpra_pts = 0.0
    elif cpra_eff < 80:
        cpra_pts = 2.0 * (cpra_eff - 20) / 60.0      # 0–2
    elif cpra_eff < 95:
        cpra_pts = 2.0 + 8.0 * (cpra_eff - 80) / 15.0  # 2–10
    elif cpra_eff < 99:
        cpra_pts = 10.0 + 5.0 * (cpra_eff - 95) / 4.0  # 10–15
    else:
        cpra_pts = 15.0 + 5.0 * (cpra_eff - 99) / 1.0  # 15–20
        cpra_pts = min(cpra_pts, 20.0)

    # Quality floor: very-low KDPI kidneys (top quality) get a small
    # premium to keep them away from low-priority recipients.
    quality_floor = max(0.0, (100.0 - kdpi) * 0.05)  # up to 5 pts

    # Survival floor: very-low EPTS recipients get a small premium so
    # they don't lose out to older/sicker candidates with marginal HLA.
    survival_floor = max(0.0, (100.0 - epts) * 0.05)  # up to 5 pts

    total = longevity + hla_score + cpra_pts + quality_floor + survival_floor

    return {
        "score": round(total, 2),
        "abo_compatible": True,
        "longevity_match": round(longevity, 2),
        "hla_score": round(hla_score, 2),
        "hla_mismatches": mm,
        "cpra_priority_points": round(cpra_pts, 2),
        "kdpi_quality_floor": round(quality_floor, 2),
        "epts_survival_floor": round(survival_floor, 2),
    }

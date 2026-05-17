"""
Allocation scoring services for the JUMP coordination layer.

Two organ families are supported, each with its own published clinical
scoring system:

  * Kidney → KAS (Kidney Allocation System): KDPI (donor quality) +
    EPTS (recipient post-transplant survival) + CPRA-weighted HLA match.
  * Liver  → MELD-Na for adults, PELD for paediatric recipients; Status
    1A overrides to top priority; HCC and other approved exception
    points are additive.

Public entry points (re-exported below) return plain dicts with the
breakdown of every contributing factor so the UI can show clinicians
*why* a recipient ranks where they do — opacity is not acceptable in
an allocation system.
"""

from .kas import (
    compute_kdpi,
    compute_epts,
    score_kidney_pair,
)
from .meld import (
    compute_meld_na,
    compute_peld,
    compute_liver_priority,
)
from .allocation import (
    rank_kidney_recipients,
    rank_liver_recipients,
    BLOOD_COMPATIBILITY,
    abo_compatible,
)

__all__ = [
    "compute_kdpi",
    "compute_epts",
    "score_kidney_pair",
    "compute_meld_na",
    "compute_peld",
    "compute_liver_priority",
    "rank_kidney_recipients",
    "rank_liver_recipients",
    "BLOOD_COMPATIBILITY",
    "abo_compatible",
]

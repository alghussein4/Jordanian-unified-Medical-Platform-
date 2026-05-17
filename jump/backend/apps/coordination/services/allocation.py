"""
End-to-end allocation: given a deceased donor, produce a ranked list of
waitlist recipients with full score breakdowns for review by the MoH.

This module is the only place that touches the ORM. The kas/meld
modules are pure functions of clinical inputs and can be unit-tested
without a database.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from django.db.models import QuerySet

from ..models import Donor, WaitingListEntry
from .kas import compute_kdpi, compute_epts, score_kidney_pair
from .meld import compute_liver_priority


# Standard ABO compatibility matrix.
# Donor blood group → set of recipient blood groups that may receive it.
# Rh factor is not used for solid-organ allocation in KAS/MELD logic.
def _abo(letter: str) -> str:
    """Strip the Rh sign from a blood-type string ('A+' → 'A')."""
    if not letter:
        return ""
    base = letter.replace("+", "").replace("-", "").upper().strip()
    return base if base in {"A", "B", "AB", "O"} else ""


BLOOD_COMPATIBILITY = {
    "O": {"O", "A", "B", "AB"},   # universal donor
    "A": {"A", "AB"},
    "B": {"B", "AB"},
    "AB": {"AB"},                  # AB can only give to AB
}


def abo_compatible(donor_blood: str, recipient_blood: str) -> bool:
    d = _abo(donor_blood)
    r = _abo(recipient_blood)
    if not d or not r:
        return False
    return r in BLOOD_COMPATIBILITY.get(d, set())


def _age_today(dob, reference: Optional[date] = None) -> Optional[int]:
    if dob is None:
        return None
    ref = reference or date.today()
    return max(0, ref.year - dob.year - (
        (ref.month, ref.day) < (dob.month, dob.day)
    ))


# ──────────────────────────────────────────────────────────────────────
# Kidney
# ──────────────────────────────────────────────────────────────────────

def rank_kidney_recipients(
    donor: Donor,
    *,
    queryset: Optional[QuerySet] = None,
    reference_date: Optional[date] = None,
) -> dict:
    """
    Return a dict shaped:

        {
          "donor": {... donor summary ...},
          "kdpi": { "kdpi": 42, "kdri_rao": 0.97, "components": {...}, "missing": [...] },
          "candidates": [
              {
                "waiting_list_entry_id": 12,
                "recipient_name": "...",
                "recipient_national_id": "...",
                "hospital": "...",
                "blood_type": "O+",
                "urgency": "urgent",
                "score": 78.4,
                "epts": { ... },
                "pair": { ... full score_kidney_pair breakdown ... },
              },
              ...
          ]
        }

    Candidates are sorted by score descending. ABO-incompatible
    recipients are included with score 0 so the UI can show them but
    visibly excluded — transparency over hiding.
    """
    donor_age = donor.donor_age or _age_today(
        getattr(donor.patient, "dob", None), reference_date
    )
    kdpi = compute_kdpi(
        age=donor_age,
        height_cm=donor.donor_height_cm,
        weight_kg=donor.donor_weight_kg,
        ethnicity_african=donor.donor_ethnicity_african,
        hypertension=donor.donor_hypertension,
        diabetes=donor.donor_diabetes,
        cod_cva=donor.donor_cod_cva,
        serum_creatinine=donor.donor_serum_creatinine,
        hcv_positive=donor.donor_hcv_positive,
        dcd=donor.is_dcd,
    )

    donor_blood = getattr(donor.patient, "blood_type", "") if donor.patient else ""

    qs = (queryset or WaitingListEntry.objects.all()).filter(
        organ_needed="kidney"
    ).select_related("recipient_patient", "hospital")

    candidates = []
    for wle in qs:
        rcp = wle.recipient_patient
        rcp_age = _age_today(rcp.dob, reference_date) if rcp else None
        epts = compute_epts(
            age=rcp_age,
            diabetes=wle.diabetes,
            prior_solid_organ_transplant=wle.prior_solid_organ_transplant,
            dialysis_start_date=wle.dialysis_start_date,
            reference_date=reference_date,
        )
        compat = abo_compatible(donor_blood, rcp.blood_type if rcp else "")
        pair = score_kidney_pair(
            kdpi=kdpi.kdpi,
            epts=epts.epts,
            abo_compatible=compat,
            donor_hla=donor.donor_hla_profile or {},
            recipient_hla=wle.hla_profile or {},
            cpra=wle.cpra,
        )

        # Urgency override: critical waitlist flag earns a +5 boost so
        # severe candidates aren't buried purely by HLA mismatch.
        urgency_bonus = {"critical": 5.0, "urgent": 2.0}.get(wle.urgency, 0.0)
        final_score = pair["score"] + (urgency_bonus if compat else 0.0)

        candidates.append({
            "waiting_list_entry_id": wle.id,
            "recipient_id": rcp.id if rcp else None,
            "recipient_name": rcp.full_name_en if rcp else "(unknown)",
            "recipient_national_id": rcp.national_id if rcp else "",
            "recipient_blood_type": rcp.blood_type if rcp else "",
            "hospital": wle.hospital.name_en if wle.hospital else "",
            "urgency": wle.urgency,
            "listed_at": wle.listed_at.isoformat() if wle.listed_at else None,
            "cpra": wle.cpra,
            "score": round(final_score, 2),
            "urgency_bonus": urgency_bonus if compat else 0.0,
            "epts": {
                "epts": epts.epts,
                "raw": epts.raw,
                "years_on_dialysis": epts.years_on_dialysis,
                "components": epts.components,
                "missing_fields": epts.missing_fields,
            },
            "pair": pair,
        })

    # Sort: ABO-compatible first (score > 0), then by score desc.
    candidates.sort(key=lambda c: (-c["score"], c["waiting_list_entry_id"]))

    return {
        "donor": _donor_summary(donor, donor_age, donor_blood),
        "kdpi": {
            "kdpi": kdpi.kdpi,
            "kdri_rao": kdpi.kdri_rao,
            "components": kdpi.components,
            "missing_fields": kdpi.missing_fields,
        },
        "candidates": candidates,
        "organ": "kidney",
    }


# ──────────────────────────────────────────────────────────────────────
# Liver
# ──────────────────────────────────────────────────────────────────────

def rank_liver_recipients(
    donor: Donor,
    *,
    queryset: Optional[QuerySet] = None,
    reference_date: Optional[date] = None,
) -> dict:
    """
    Liver ranking is recipient-driven: MELD-Na/PELD scores depend on
    the recipient's labs, not on donor characteristics (apart from
    ABO compatibility). Status 1A always wins.
    """
    donor_blood = getattr(donor.patient, "blood_type", "") if donor.patient else ""
    donor_age = donor.donor_age or _age_today(
        getattr(donor.patient, "dob", None), reference_date
    )

    qs = (queryset or WaitingListEntry.objects.all()).filter(
        organ_needed="liver"
    ).select_related("recipient_patient", "hospital")

    candidates = []
    for wle in qs:
        rcp = wle.recipient_patient
        compat = abo_compatible(donor_blood, rcp.blood_type if rcp else "")
        priority = compute_liver_priority(
            dob=rcp.dob if rcp else None,
            bilirubin=wle.lab_bilirubin,
            inr=wle.lab_inr,
            creatinine=wle.lab_creatinine,
            sodium=wle.lab_sodium,
            albumin=wle.lab_albumin,
            on_dialysis=wle.on_dialysis,
            status_1a=wle.liver_status_1a,
            hcc_exception_points=wle.liver_hcc_exception_points,
            abo_compatible=compat,
            reference_date=reference_date,
        )
        candidates.append({
            "waiting_list_entry_id": wle.id,
            "recipient_id": rcp.id if rcp else None,
            "recipient_name": rcp.full_name_en if rcp else "(unknown)",
            "recipient_national_id": rcp.national_id if rcp else "",
            "recipient_blood_type": rcp.blood_type if rcp else "",
            "recipient_age": _age_today(rcp.dob, reference_date) if rcp else None,
            "hospital": wle.hospital.name_en if wle.hospital else "",
            "urgency": wle.urgency,
            "listed_at": wle.listed_at.isoformat() if wle.listed_at else None,
            "labs_updated_at": (
                wle.labs_updated_at.isoformat() if wle.labs_updated_at else None
            ),
            "score": priority["score"],
            "priority": priority,
        })

    # Sort by score desc (Status 1A → 100 floats to top automatically).
    candidates.sort(key=lambda c: (-c["score"], c["waiting_list_entry_id"]))

    return {
        "donor": _donor_summary(donor, donor_age, donor_blood),
        "candidates": candidates,
        "organ": "liver",
    }


# ──────────────────────────────────────────────────────────────────────

def _donor_summary(donor: Donor, age, blood) -> dict:
    return {
        "id": donor.id,
        "name": donor.patient.full_name_en if donor.patient else "",
        "national_id": donor.patient.national_id if donor.patient else "",
        "kind": donor.kind,
        "is_dcd": donor.is_dcd,
        "age": age,
        "blood_type": blood,
        "organs_pledged": donor.organs_pledged or [],
        "registered_at": donor.registered_at.isoformat() if donor.registered_at else None,
        "registering_hospital": (
            donor.registering_hospital.name_en if donor.registering_hospital else ""
        ),
    }

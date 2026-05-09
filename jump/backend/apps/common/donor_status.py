"""Shared donor-pathway constants.

Lives in ``apps.common`` rather than ``apps.coordination`` so that
``apps.patients.models`` (which adds a ``donor_status`` field) can import
it without creating a circular dependency between the two model modules.
"""

DONOR_PATIENT_STATUS = (
    ("admitted", "Admitted"),
    ("potential_donor_flagged", "Potential Donor Flagged"),
    ("brain_death_confirmed", "Brain Death Confirmed"),
    ("family_approached", "Family Approached"),
    ("family_consented", "Family Consented"),
    ("organs_assessed", "Organs Assessed"),
    ("submitted_to_moh", "Submitted to MoH"),
    ("moh_approved", "MoH Approved"),
    ("harvest_in_progress", "Harvest In Progress"),
    ("organs_procured", "Organs Procured"),
    ("case_closed", "Case Closed"),
)

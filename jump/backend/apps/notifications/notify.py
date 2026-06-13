"""Best-effort, never-raises notification dispatcher.

Round 2 behaviour: writes a ``NotificationLog`` row + emits a console line.
Round 3 will swap the body of :func:`send` to also enqueue a real email.

Public API:
    send(trigger_event, recipient_user, case_id=None, case_type="",
         sender_user=None, extra_context=None) -> NotificationLog | None
    send_to_many(trigger_event, recipients, **kwargs)            -> None

Recipient-lookup helpers (return Python lists, deduplicated by id):
    doctors_at(hospital), role_at(hospital, role),
    moh_assigned_to(hospital), all_moh()
"""

from __future__ import annotations

import logging

from django.conf import settings
from django.db import transaction

logger = logging.getLogger(__name__)


EVENT_SUBJECTS = {
    "lab_result_uploaded":         "JUMP — New lab result uploaded",
    "imaging_result_uploaded":     "JUMP — New imaging result uploaded",
    "radiology_report_signed":     "JUMP — Radiology report signed",
    "donor_case_submitted_to_moh": "JUMP — Donor case submitted to MoH",
    "match_proposed_by_moh":       "JUMP — Match proposed by MoH",
    "harvest_approved":            "JUMP — Harvest APPROVED",
    "harvest_rejected":            "JUMP — Harvest rejected",
    "cold_ischemia_warning_50pct": "JUMP — Cold ischemia at 50%",
    "cold_ischemia_warning_20pct": "JUMP — URGENT: Cold ischemia at 20%",
    "family_consent_package_ready":"JUMP — Family consent package ready",
    "living_donor_moh_approved":   "JUMP — Living donor application APPROVED",
    "living_donor_moh_rejected":   "JUMP — Living donor application rejected",
    "donor_moh_approved":          "JUMP — Donor APPROVED by MoH",
    "donor_moh_rejected":          "JUMP — Donor rejected by MoH",
    "new_donor_registered_portal": "JUMP — New donor registered via portal",
    "patient_file_generated":      "JUMP — Patient file generated",
    "blood_supply_request_to_moh": "JUMP — Blood supply request from hospital",
}


def _deep_link(case_id):
    if case_id is None:
        return ""
    base = "http://localhost:5000" if settings.DEBUG else "https://jump-jo.com"
    return f"{base}/app/cases/{case_id}"


def _build_body(event, recipient_user, case_id, case_type, extra):
    parts = [
        EVENT_SUBJECTS.get(event, event),
        "",
        f"Hello {getattr(recipient_user, 'full_name', '') or 'colleague'},",
        "",
        f"Trigger: {event}",
    ]
    if case_type and case_id:
        parts.append(f"Case: {case_type} #{case_id}")
    elif case_id:
        parts.append(f"Case: #{case_id}")
    for k, v in (extra or {}).items():
        parts.append(f"{k}: {v}")
    link = _deep_link(case_id)
    if link:
        parts += ["", f"View in JUMP: {link}"]
    return "\n".join(parts)


def send(trigger_event, recipient_user, case_id=None, case_type="",
         *, sender_user=None, extra_context=None):
    """Build + log a notification. Never raises; returns the row or None."""
    if recipient_user is None:
        return None
    # Deferred import: this module is imported by views/tasks at startup,
    # but ``NotificationLog`` requires the app registry to be ready.
    try:
        from .models import NotificationLog
    except Exception:
        return None
    try:
        recipient_email = getattr(recipient_user, "email", "") or ""
        subject = EVENT_SUBJECTS.get(trigger_event, f"JUMP — {trigger_event}")
        body = _build_body(trigger_event, recipient_user, case_id, case_type, extra_context or {})
        # The sender FK is nullable, so we accept anonymous/system callers.
        sender = sender_user
        if sender is not None and not getattr(sender, "is_authenticated", True):
            sender = None
        with transaction.atomic():
            log = NotificationLog.objects.create(
                trigger_event=trigger_event,
                case_id=case_id,
                case_type=case_type or "",
                sender_user=sender,
                recipient_user=recipient_user,
                recipient_email=recipient_email,
                subject=subject,
                body_text=body,
                status="logged",
            )
        # Console stand-in for round-3 email delivery.
        line = (
            f"[notify] {trigger_event} -> {recipient_email} "
            f"({getattr(recipient_user, 'full_name', '') or '?'}) "
            f"case={case_type or '-'}#{case_id if case_id is not None else '-'}"
        )
        logger.info(line)
        print(line, flush=True)
        return log
    except Exception as e:
        logger.warning("notify.send failed silently: %s", e)
        return None


def send_to_many(trigger_event, recipients, **kwargs):
    """Dispatch to a list/queryset of users, deduplicated by id."""
    seen = set()
    for r in (recipients or []):
        if r is None:
            continue
        rid = getattr(r, "id", None) or getattr(r, "pk", None)
        if rid in seen:
            continue
        seen.add(rid)
        send(trigger_event, r, **kwargs)


# ──────────────────────────────────────────────────────────────────────────
#  Recipient-lookup helpers
# ──────────────────────────────────────────────────────────────────────────

def doctors_at(hospital):
    if not hospital:
        return []
    from apps.accounts.models import User
    return list(User.objects.filter(hospital=hospital, role="DOCTOR", is_active=True))


def role_at(hospital, role):
    """All active users at a hospital with the given role."""
    if not hospital:
        return []
    from apps.accounts.models import User
    return list(User.objects.filter(hospital=hospital, role=role, is_active=True))


def moh_assigned_to(hospital):
    """All MoH coordinators linked to ``hospital`` via MohHospitalAssignment."""
    if not hospital:
        return []
    from apps.accounts.models import MohHospitalAssignment, User
    moh_ids = MohHospitalAssignment.objects.filter(
        hospital=hospital
    ).values_list("moh_user_id", flat=True)
    return list(User.objects.filter(id__in=list(moh_ids), is_active=True))


def all_moh():
    from apps.accounts.models import User
    return list(User.objects.filter(role="MOH", is_active=True))

from celery import shared_task
from django.db import transaction
from django.db.models import F


@shared_task
def tick_cold_ischemia():
    """Decrement ``time_remaining_seconds`` on every active match by 60s.
    The frontend ticks per-second client-side; this is the source of truth.

    Round 2 addendum: also fires cold-ischemia warning notifications when a
    match crosses the 50% or 20% remaining-window threshold. We dedupe by
    looking up existing ``NotificationLog`` rows so each match fires each
    threshold at most once even though the ticker runs every minute.
    """
    from .models import Match  # local import to avoid app loading issues

    with transaction.atomic():
        active_qs = Match.objects.filter(
            status__in=["proposed", "awaiting_moh", "awaiting_family", "approved"],
            time_remaining_seconds__gt=0,
        )
        # Snapshot the pre-decrement state so we can reason about thresholds.
        before = list(
            active_qs.values(
                "id", "time_remaining_seconds", "cold_ischemia_window_seconds"
            )
        )
        active_qs.update(time_remaining_seconds=F("time_remaining_seconds") - 60)
        # Mark expired
        Match.objects.filter(
            status__in=["proposed", "awaiting_moh", "awaiting_family", "approved"],
            time_remaining_seconds__lte=0,
        ).update(status="expired")

    # Threshold notifications run *outside* the transaction to keep notify
    # failures from rolling back the tick.
    try:
        _emit_cold_ischemia_warnings(before)
    except Exception:
        pass

    return "ok"


def _emit_cold_ischemia_warnings(snapshots):
    from .models import Match

    try:
        from apps.notifications.models import NotificationLog
        from apps.notifications.notify import (
            doctors_at, send_to_many, all_moh, role_at,
        )
    except Exception:
        return  # notifications app not installed yet — silent.

    for snap in snapshots:
        window = snap["cold_ischemia_window_seconds"] or 0
        if window <= 0:
            continue
        # Post-decrement remaining is what matters.
        remaining_after = max(0, snap["time_remaining_seconds"] - 60)
        match_id = snap["id"]
        threshold_50 = window * 0.50
        threshold_20 = window * 0.20

        if remaining_after <= threshold_20:
            event = "cold_ischemia_warning_20pct"
        elif remaining_after <= threshold_50:
            event = "cold_ischemia_warning_50pct"
        else:
            continue

        # Dedupe: only fire each threshold once per match.
        if NotificationLog.objects.filter(
            case_id=match_id, case_type="match", trigger_event=event
        ).exists():
            continue

        match = Match.objects.filter(id=match_id).select_related(
            "donor__registering_hospital", "waiting_list_entry__hospital",
        ).first()
        if not match:
            continue

        donor_h = match.donor.registering_hospital if match.donor else None
        recip_h = match.waiting_list_entry.hospital if match.waiting_list_entry else None
        recipients = (
            doctors_at(donor_h)
            + role_at(donor_h, "HOSPITAL_COORDINATOR")
            + doctors_at(recip_h)
            + role_at(recip_h, "HOSPITAL_COORDINATOR")
        )
        if event == "cold_ischemia_warning_20pct":
            recipients += all_moh()
        send_to_many(
            event, recipients, case_id=match_id, case_type="match",
            extra_context={
                "remaining_minutes": int(remaining_after / 60),
                "window_minutes": int(window / 60),
            },
        )

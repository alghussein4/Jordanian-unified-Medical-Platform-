from celery import shared_task
from django.db import transaction
from django.db.models import F


@shared_task
def tick_cold_ischemia():
    """Decrements time_remaining_seconds on every active match by 60s.
    The frontend ticks per-second client-side; this is the source of truth."""
    from .models import Match  # local import to avoid app loading issues

    with transaction.atomic():
        active = Match.objects.filter(
            status__in=["proposed", "awaiting_moh", "awaiting_family", "approved"],
            time_remaining_seconds__gt=0,
        )
        active.update(time_remaining_seconds=F("time_remaining_seconds") - 60)
        # Mark expired
        Match.objects.filter(
            status__in=["proposed", "awaiting_moh", "awaiting_family", "approved"],
            time_remaining_seconds__lte=0,
        ).update(status="expired")
    return "ok"

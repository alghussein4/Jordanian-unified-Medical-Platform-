"""Staging-only failure injection for the metrics-scrape deadman canary.

The nightly canary (``apps.common.tasks.run_metrics_scrape_canary``)
proves the ``MetricsScrapeFailing`` deadman rule still fires by
deliberately making the staging ``/api/v1/metrics`` scrape fail for
~15 minutes, asserting the alert appears in Alertmanager, then restoring
the scrape and asserting it resolves.

The lever is a short-lived flag in the shared Django cache (Redis), set
by the canary and read by ``MetricsView`` on every scrape. While the
flag is armed AND the staging-only ``METRICS_SCRAPE_CANARY_ENABLED``
setting is true, ``MetricsView`` returns 404 — the same response a
wrong/missing ``METRICS_SCRAPE_TOKEN`` produces, which is exactly the
failure shape ``MetricsScrapeFailing`` exists to catch (a present-but-red
scrape target → ``up == 0``). This mirrors the philosophy of
``force_audit_failure``: a deliberately destructive operation, gated so
it can NEVER run in production.

Two independent guards keep this inert in prod:

  * ``METRICS_SCRAPE_CANARY_ENABLED`` defaults False and is only set in
    the staging settings overlay. ``is_scrape_failure_armed`` checks it
    FIRST, so prod never even reads the cache.
  * The armed flag carries a bounded TTL, so a canary that crashes
    mid-run cannot leave the scrape wedged 404ing — the injection
    self-heals when the TTL expires even if ``disarm_scrape_failure``
    is never reached.
"""

from __future__ import annotations

import time

from django.conf import settings
from django.core.cache import cache

# Cache key holding the wall-clock unix timestamp at which the armed
# failure injection should be considered expired. Stored with a matching
# cache TTL so the backend also drops it on its own; the timestamp is a
# second guard against a backend that ignores/relaxes TTLs.
_FAILURE_FLAG_KEY = "metrics_scrape_canary:fail_until"


def _enabled() -> bool:
    return bool(getattr(settings, "METRICS_SCRAPE_CANARY_ENABLED", False))


def arm_scrape_failure(ttl_seconds: int) -> None:
    """Arm the failure injection for ``ttl_seconds``.

    Stores the absolute expiry timestamp under a cache key with a
    matching TTL. Called only by the canary task.
    """
    ttl = max(1, int(ttl_seconds))
    expiry = int(time.time()) + ttl
    cache.set(_FAILURE_FLAG_KEY, expiry, timeout=ttl)


def disarm_scrape_failure() -> None:
    """Restore the scrape immediately by clearing the armed flag."""
    cache.delete(_FAILURE_FLAG_KEY)


def is_scrape_failure_armed() -> bool:
    """True only when the canary failure injection should return 404.

    Cheap and prod-inert: returns False immediately unless the
    staging-only ``METRICS_SCRAPE_CANARY_ENABLED`` setting is on, so a
    production ``MetricsView`` never touches the cache.
    """
    if not _enabled():
        return False
    expiry = cache.get(_FAILURE_FLAG_KEY)
    if not expiry:
        return False
    try:
        return time.time() < float(expiry)
    except (TypeError, ValueError):
        return False

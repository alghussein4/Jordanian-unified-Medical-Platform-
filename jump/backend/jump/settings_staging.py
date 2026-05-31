"""Staging-only Django settings overlay.

Extends ``jump.settings`` with staging-specific configuration that must
**never** be active in production. In particular, this module is the
only place the audit-alert canary Beat entry is registered: the canary
calls ``force_audit_failure`` which intentionally drops audit rows.

Activate by setting ``DJANGO_SETTINGS_MODULE=jump.settings_staging`` on
the staging deployment (Django API, Celery worker, and Celery Beat all
need it so the task is registered and the schedule is picked up).
"""

from celery.schedules import crontab

from .settings import *  # noqa: F401,F403
from .settings import CELERY_BEAT_SCHEDULE  # noqa: F401  (re-import for clarity)

import os

# ── Audit alert canaries (staging only) ───────────────────────────────────
# See jump/backend/ops/README.md ("Staging canary") for the full rationale.
# These tasks drive the warning and page thresholds via force_audit_failure
# and assert AuditRecordFailures{Warning,Page} fire within the documented
# windows. Registering either of these in prod settings would drop real
# audit rows nightly — do not move them.
#
# ⚠ The page-severity canary uses action="canary.page", which would match
# the AuditRecordFailuresPage rule and — without staging-specific routing —
# pages the real on-call rotation. Before enabling the page Beat entry on
# any staging Alertmanager, verify that alerts with action="canary.page"
# route to the drill channel and NOT to the real pager (see README →
# "Staging canary" → routing verification).
CELERY_BEAT_SCHEDULE = {
    **CELERY_BEAT_SCHEDULE,
    "audit-alert-canary": {
        "task": "apps.common.tasks.run_audit_alert_canary",
        # 03:17 nightly — off-hours, off the top of the hour to avoid
        # colliding with other scheduled jobs.
        "schedule": crontab(hour=3, minute=17),
    },
    "audit-alert-page-canary": {
        "task": "apps.common.tasks.run_audit_alert_page_canary",
        # 04:17 nightly — staggered an hour after the warning canary so
        # the two runs don't overlap their emission/poll windows and
        # confuse each other's Alertmanager assertions, and still
        # off-hours / off the top of the hour.
        "schedule": crontab(hour=4, minute=17),
    },
    # Page-canary routing regression check. Resolves the staging
    # Alertmanager's actual routing for the page-canary label set and
    # fails loudly to the drill channel if the dispatched receiver is
    # anything other than STAGING_DRILL_RECEIVER — i.e. if a later
    # route refactor has dropped or reordered the
    # action=~"canary\..*" carve-out and the next page-canary run
    # would wake the real on-call rotation.
    #
    # Scheduled at 02:17 — ~2h before the page canary's 04:17 UTC run,
    # leaving the on-call drill lead time to fix routing before the
    # canary actually pages. Independent of the canary's own Beat
    # entry on purpose: a routing regression must be caught even when
    # the canary is paused for planned Alertmanager maintenance.
    "audit-page-canary-routing-check": {
        "task": "apps.common.tasks.check_audit_page_canary_routing",
        "schedule": crontab(hour=2, minute=17),
    },
    # Warning-canary routing regression check. Same shape as the
    # page-canary routing check above, but asserts the receiver for
    # the warning canary's label set (action="canary.warning",
    # AuditRecordFailuresWarning, severity="warning"). Catches a
    # route refactor that drops the action=~"canary\..*" carve-out
    # before the warning canary's next nightly run misreports its
    # appear-phase poll as "did not appear" and sends ops chasing
    # the rule file instead of the routing config.
    #
    # Scheduled at 01:17 — ~2h before the warning canary's 03:17 UTC
    # run, leaving the on-call drill lead time to fix routing before
    # the canary runs. Independent of the canary's own Beat entry on
    # purpose: a routing regression must be caught even when the
    # canary is paused for planned Alertmanager maintenance.
    "audit-warning-canary-routing-check": {
        "task": "apps.common.tasks.check_audit_warning_canary_routing",
        "schedule": crontab(hour=1, minute=17),
    },
    # Staging Alertmanager uptime probe. Runs every 15 minutes, tracks
    # consecutive failures in the Django cache, and posts a distinct
    # "Alertmanager dependency unavailable" message to the drill channel
    # only after STAGING_ALERTMANAGER_PROBE_FAILURE_THRESHOLD (default 3)
    # consecutive failures — i.e. after ~45 minutes of sustained outage.
    #
    # Independent of the canaries and the routing check on purpose: when
    # staging Alertmanager itself goes silent for days (network change,
    # cert expiry, upgrade gone wrong) this is the ONE escalation surface
    # that says "the dependency is down" rather than "the rule fired late"
    # or "routing regressed". See ops/README.md → "Staging Alertmanager
    # uptime probe".
    "staging-alertmanager-probe": {
        "task": "apps.common.tasks.probe_staging_alertmanager",
        "schedule": crontab(minute="*/15"),
    },
    # Staging Prometheus uptime probe. Runs every 5 minutes, tracks
    # consecutive failures in the Django cache, and posts a distinct
    # "Prometheus dependency unavailable" message to the drill channel
    # only after STAGING_PROMETHEUS_PROBE_FAILURE_THRESHOLD (default 3)
    # consecutive failures — i.e. after ~15 minutes of sustained outage.
    #
    # The nightly canary's "scrape target down" pre-check only runs at
    # the canary cadence, so a dead staging Prometheus between canary
    # runs would go unnoticed for up to 24 hours — during which the
    # ENTIRE scrape-based escalation stack is blind (every counter the
    # alert rules depend on stops being collected). This probe surfaces
    # that within minutes instead. Independent of the Alertmanager probe
    # on purpose: a dead Prometheus and a dead Alertmanager are distinct
    # outages with distinct fixes. See ops/README.md → "Staging
    # Prometheus uptime probe".
    "staging-prometheus-probe": {
        "task": "apps.common.tasks.probe_staging_prometheus",
        "schedule": crontab(minute="*/5"),
    },
    # Staging metrics-scraper check-in probe. Runs every 5 minutes,
    # tracks consecutive missed check-ins in the Django cache, and posts a
    # distinct "metrics scraper MISSED CHECK-IN" message to the drill
    # channel only after STAGING_METRICS_SCRAPER_PROBE_FAILURE_THRESHOLD
    # (default 3) consecutive misses. On the first successful check-in
    # after a streak that crossed the threshold it posts a distinct
    # "check-ins RESUMED (was silent for ~X)" message — the close-the-loop
    # signal the Prometheus deadman rules (MetricsScrapeAbsent /
    # MetricsScrapeFailing) cannot send on their own (they only fire when
    # the scrape goes silent, never when it comes back).
    #
    # Independent of the Prometheus uptime probe on purpose: Prometheus
    # itself can be perfectly healthy while its scrape of /api/v1/metrics
    # silently fails (bad METRICS_SCRAPE_TOKEN, wrong network), which is a
    # distinct outage with a distinct fix. See ops/README.md →
    # "Metrics-scraper check-in".
    "staging-metrics-scraper-probe": {
        "task": "apps.common.tasks.probe_staging_metrics_scraper",
        "schedule": crontab(minute="*/5"),
    },
    # Routing-check liveness watchdog. Each of the two routing-check
    # Beat entries above only protects against silent route-config
    # drift if it actually runs — if Celery Beat is stopped, the
    # staging settings module fails to load, or the task raises
    # before reaching its drill-channel post, the routing checks go
    # silent and the canary's misreport becomes the only signal
    # again, defeating the lead-time-before-canary design.
    #
    # This watchdog runs hourly, reads each routing check's
    # last-success timestamp from the shared cache, and posts a
    # distinct "routing-check heartbeat missed" message to the drill
    # channel for any check that hasn't successfully run within
    # STAGING_CANARY_ROUTING_CHECK_MAX_AGE_SECONDS (default 26h, ~2h
    # grace over the 24h cadence). Independent of the routing checks
    # themselves on purpose — a watchdog that lives inside the thing
    # it watches cannot detect the thing being dead. See
    # ops/README.md → "Staging canary" → "Routing-check heartbeat
    # watchdog".
    "audit-canary-routing-check-heartbeat": {
        "task": "apps.common.tasks.check_canary_routing_check_heartbeat",
        "schedule": crontab(minute=37),
    },
    # Metrics-scrape deadman canary. Proves MetricsScrapeFailing (the
    # deadman on the /api/v1/metrics scrape itself) still fires: it arms
    # a staging-only failure injection that makes MetricsView return 404
    # for ~15-20 min, asserts MetricsScrapeFailing appears in
    # Alertmanager, restores the scrape, and asserts it resolves. See
    # ops/README.md → "Metrics-scrape deadman canary".
    #
    # ⚠ While this canary runs it deliberately BLINDS the staging audit
    # scrape (every audit alert goes to "no data" for the window) — that
    # is the point, and MetricsScrapeFailing firing announces it.
    # Scheduled at 05:17 — an hour after the page canary's 04:17 run so
    # the two never overlap (a blinded scrape would invalidate the audit
    # canary's emission assertions). MetricsScrapeFailing is
    # severity=warning, which routes to the drill channel, NOT the pager,
    # so no action-label carve-out is needed; the failure injection only
    # works because METRICS_SCRAPE_CANARY_ENABLED is set below. To pause
    # the canary, comment this entry out (do NOT merely unset the flag —
    # that makes every nightly run fail loudly to the drill channel).
    "metrics-scrape-canary": {
        "task": "apps.common.tasks.run_metrics_scrape_canary",
        "schedule": crontab(hour=5, minute=17),
    },
}

# Base URL of the staging Alertmanager the canary polls (e.g.
# "https://alertmanager.staging.example.com"). The task fails loudly if
# this is unset — without it there is no way to verify the alert fired.
STAGING_ALERTMANAGER_URL = os.environ.get("STAGING_ALERTMANAGER_URL") or None

# Master switch for the metrics-scrape deadman canary's failure
# injection. When true, MetricsView returns 404 (a failed scrape) while
# the canary's short-lived cache flag is armed, deliberately driving
# up{job="jump-backend-audit-metrics"} to 0 so run_metrics_scrape_canary
# can prove MetricsScrapeFailing fires. Defaults TRUE in this
# staging-only overlay so the Beat entry above works out of the box;
# the base settings module never defines it, so prod MetricsView never
# even reads the flag (is_scrape_failure_armed short-circuits on it).
# Set METRICS_SCRAPE_CANARY_ENABLED=0/false to disable injection, but
# prefer commenting out the Beat entry to pause the canary — a scheduled
# run with injection disabled fails loudly to the drill channel by
# design.
METRICS_SCRAPE_CANARY_ENABLED = os.environ.get(
    "METRICS_SCRAPE_CANARY_ENABLED", "true"
).lower() not in ("0", "false", "no", "off", "")

# Incoming-webhook URL for the staging drill channel (Slack / Mattermost /
# generic). Canary assertion failures post here. This is the drill channel,
# NOT the real on-call pager.
STAGING_DRILL_WEBHOOK_URL = os.environ.get("STAGING_DRILL_WEBHOOK_URL") or None

# Name of the Alertmanager receiver the page canary MUST route to (the
# drill-channel webhook receiver, NOT the real on-call pager receiver).
# Used by ``apps.common.tasks.check_audit_page_canary_routing`` to assert
# that staging Alertmanager has not silently dropped the
# action=~"canary\..*" carve-out. Must match the ``receivers[].name``
# entry in the staging Alertmanager config that fronts the drill channel.
STAGING_DRILL_RECEIVER = os.environ.get("STAGING_DRILL_RECEIVER") or None

# Number of consecutive failed probes of the staging Alertmanager (via
# ``GET /api/v2/status``) before
# ``apps.common.tasks.probe_staging_alertmanager`` posts a distinct
# "Alertmanager dependency unavailable" message to the drill channel.
# At the default 15-minute probe cadence the default of 3 corresponds to
# ~45 minutes of sustained unavailability — long enough to ignore
# transient network blips, short enough to surface a real outage well
# before the next nightly canary run silently fails.
STAGING_ALERTMANAGER_PROBE_FAILURE_THRESHOLD = int(
    os.environ.get("STAGING_ALERTMANAGER_PROBE_FAILURE_THRESHOLD", "3")
)

# Probe cadence in seconds. MUST match the Beat schedule above
# (``crontab(minute="*/15")`` → 900s). Only used to translate a failure
# streak into the "was down for ~X" estimate on the recovery post the
# probe sends on the first success after an outage — the escalation
# logic itself never depends on it, so a stale value here only skews the
# cosmetic duration text, never whether the probe posts. Kept in sync
# with the schedule here so retuning the cadence updates both at once.
STAGING_ALERTMANAGER_PROBE_CADENCE_SECONDS = int(
    os.environ.get("STAGING_ALERTMANAGER_PROBE_CADENCE_SECONDS", str(15 * 60))
)

# Base URL of the staging Prometheus the canary queries to confirm the
# `audit_record_failures_total` scrape target is healthy before (and
# during) emission. If unset the pre/in-flight scrape check is skipped
# and the canary falls back to its previous behaviour of waiting out
# the full appear deadline before declaring a generic "did not appear"
# failure — wiring this URL in turns that 15-minute timeout into a
# fast, specifically-actionable "scrape target is down" message that
# points ops at Prometheus rather than Alertmanager.
STAGING_PROMETHEUS_URL = os.environ.get("STAGING_PROMETHEUS_URL") or None

# Optional override for the Prometheus scrape job name(s) the canary
# treats as the metrics endpoint(s). Defaults to "jump-backend" (matches
# the `service="jump-backend"` label the audit alert rule expression
# filters on).
#
# STAGING_PROMETHEUS_SCRAPE_JOBS (plural) takes a comma-separated list
# for the case where an audit rule is refactored to span more than one
# service (e.g. `service=~"jump-backend|jump-worker"`): the canary then
# verifies EVERY one of those scrape targets, so a dead target the rule
# covers cannot let the canary pass while the audit metric never rises
# for that service. STAGING_PROMETHEUS_SCRAPE_JOB (singular) is kept for
# backwards compatibility and used when the plural form is unset.
STAGING_PROMETHEUS_SCRAPE_JOBS = (
    os.environ.get("STAGING_PROMETHEUS_SCRAPE_JOBS") or None
)
STAGING_PROMETHEUS_SCRAPE_JOB = (
    os.environ.get("STAGING_PROMETHEUS_SCRAPE_JOB") or None
)

# Number of consecutive failed probes of staging Prometheus' liveness
# endpoint (via ``GET /-/healthy``) before
# ``apps.common.tasks.probe_staging_prometheus`` posts a distinct
# "Prometheus dependency unavailable" message to the drill channel.
# At the default 5-minute probe cadence the default of 3 corresponds to
# ~15 minutes of sustained unavailability — long enough to ignore
# transient network blips, short enough to surface a dead Prometheus
# within minutes instead of waiting up to 24h for the next nightly
# canary's scrape-target pre-check to notice. Uses the same
# STAGING_PROMETHEUS_URL as the canary's scrape-target health check.
STAGING_PROMETHEUS_PROBE_FAILURE_THRESHOLD = int(
    os.environ.get("STAGING_PROMETHEUS_PROBE_FAILURE_THRESHOLD", "3")
)

# Prometheus probe cadence in seconds. MUST match the Beat schedule
# above (``crontab(minute="*/5")`` → 300s). Only used to translate a
# failure streak into the "was down for ~X" estimate on the recovery
# post the probe sends on the first success after an outage — the
# escalation logic itself never depends on it, so a stale value here
# only skews the cosmetic duration text, never whether the probe posts.
# Kept in sync with the schedule here so retuning the cadence updates
# both at once.
STAGING_PROMETHEUS_PROBE_CADENCE_SECONDS = int(
    os.environ.get("STAGING_PROMETHEUS_PROBE_CADENCE_SECONDS", str(5 * 60))
)

# Prometheus scrape job whose synthetic ``up`` series proves
# /api/v1/metrics is being scraped, used by
# ``apps.common.tasks.probe_staging_metrics_scraper``. Defaults to
# "jump-backend-audit-metrics" to match the job the deadman rules watch
# (``up{job="jump-backend-audit-metrics"}`` in
# ops/prometheus/audit_alerts.yml). Override here only if the staging
# Prometheus scrape config names that job differently.
STAGING_METRICS_SCRAPE_JOB = (
    os.environ.get("STAGING_METRICS_SCRAPE_JOB") or None
)

# Number of consecutive missed check-ins (no successful scrape of
# /api/v1/metrics) before ``apps.common.tasks.probe_staging_metrics_scraper``
# posts a distinct "metrics scraper MISSED CHECK-IN" message to the drill
# channel. At the default 5-minute probe cadence the default of 3
# corresponds to ~15 minutes of sustained silence — long enough to ignore
# a transient scrape blip, short enough to surface a misconfigured scraper
# (bad METRICS_SCRAPE_TOKEN, wrong network) quickly. Uses the same
# STAGING_PROMETHEUS_URL as the Prometheus probe and canary.
STAGING_METRICS_SCRAPER_PROBE_FAILURE_THRESHOLD = int(
    os.environ.get("STAGING_METRICS_SCRAPER_PROBE_FAILURE_THRESHOLD", "3")
)

# Metrics-scraper probe cadence in seconds. MUST match the Beat schedule
# above (``crontab(minute="*/5")`` → 300s). Only used to translate a
# missed-check-in streak into the "was silent for ~X" estimate on the
# resume post — the escalation logic itself never depends on it, so a
# stale value here only skews the cosmetic duration text, never whether
# the probe posts. Kept in sync with the schedule here so retuning the
# cadence updates both at once.
STAGING_METRICS_SCRAPER_PROBE_CADENCE_SECONDS = int(
    os.environ.get(
        "STAGING_METRICS_SCRAPER_PROBE_CADENCE_SECONDS", str(5 * 60)
    )
)

# Lookback window (in seconds) over which a single successful scrape
# counts as the scraper "checking in". Defaults to 15 minutes to match
# the deadman rules' window (30× the 30s scrape_interval) so the probe and
# the MetricsScrape* alerts agree on what "checking in" means.
STAGING_METRICS_SCRAPER_PROBE_LOOKBACK_SECONDS = int(
    os.environ.get(
        "STAGING_METRICS_SCRAPER_PROBE_LOOKBACK_SECONDS", str(15 * 60)
    )
)

# Maximum age (in seconds) of a routing check's last successful run
# before ``apps.common.tasks.check_canary_routing_check_heartbeat``
# posts a distinct "routing-check heartbeat missed" message to the
# drill channel. Each routing check runs daily at 01:17 / 02:17 UTC,
# so 24h would alert on the slightest scheduling jitter; the default
# 26h gives ~2h of grace before the watchdog escalates. Override here
# if the routing-check cadence is changed.
STAGING_CANARY_ROUTING_CHECK_MAX_AGE_SECONDS = int(
    os.environ.get("STAGING_CANARY_ROUTING_CHECK_MAX_AGE_SECONDS", str(26 * 60 * 60))
)

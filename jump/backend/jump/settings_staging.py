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

# ── Audit alert canary (staging only) ─────────────────────────────────────
# See jump/backend/ops/README.md ("Staging canary") for the full rationale.
# The task drives the warning threshold via force_audit_failure and asserts
# AuditRecordFailuresWarning fires within the documented window. Registering
# this in prod settings would drop real audit rows nightly — do not move it.
CELERY_BEAT_SCHEDULE = {
    **CELERY_BEAT_SCHEDULE,
    "audit-alert-canary": {
        "task": "apps.common.tasks.run_audit_alert_canary",
        # 03:17 nightly — off-hours, off the top of the hour to avoid
        # colliding with other scheduled jobs.
        "schedule": crontab(hour=3, minute=17),
    },
}

# Base URL of the staging Alertmanager the canary polls (e.g.
# "https://alertmanager.staging.example.com"). The task fails loudly if
# this is unset — without it there is no way to verify the alert fired.
STAGING_ALERTMANAGER_URL = os.environ.get("STAGING_ALERTMANAGER_URL") or None

# Incoming-webhook URL for the staging drill channel (Slack / Mattermost /
# generic). Canary assertion failures post here. This is the drill channel,
# NOT the real on-call pager.
STAGING_DRILL_WEBHOOK_URL = os.environ.get("STAGING_DRILL_WEBHOOK_URL") or None

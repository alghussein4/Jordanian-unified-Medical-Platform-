"""Celery tasks for the ``common`` app.

The only task here is the staging audit-alert canary. It is registered
via the Celery Beat schedule in ``jump/settings_staging.py`` **only** —
never in prod settings, because the underlying ``force_audit_failure``
management command intentionally drops audit rows.

The canary closes the gap between quarterly fire drills: it runs nightly
in staging, drives the warning threshold, and asserts the
``AuditRecordFailuresWarning`` alert fires (and resolves) within the
windows documented in ``jump/backend/ops/README.md`` ("Staging canary").
On any assertion failure it posts to the drill channel webhook with the
failing assertion and a link back to the staging Alertmanager so the
on-call lead can decide whether to run the full drill before the next
prod deploy of alert config.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from celery import shared_task
from django.conf import settings
from django.core.management import call_command

logger = logging.getLogger(__name__)


CANARY_ACTION = "canary.warning"
CANARY_ENTITY_TYPE = "CanaryEntity"
CANARY_ALERT_NAME = "AuditRecordFailuresWarning"
CANARY_SEVERITY = "warning"

# Warning rule is rate(...[5m]) > 0 for 10m. 24 failures * 30s interval
# = ~12 min of sustained pressure, which clears the 5m rate window + 10m
# `for:` with a small safety margin. Mirrors the README "Fire drill"
# warning-variant invocation.
_CANARY_COUNT = 24
_CANARY_INTERVAL_SECONDS = 30

# Alert must appear within 5m rate window + 10m `for:` + 30s evaluation
# jitter from the first failure.
_APPEAR_DEADLINE_SECONDS = 15 * 60
# Alert must resolve within 5m rate window draining + evaluation jitter
# from the last failure.
_RESOLVE_DEADLINE_SECONDS = 10 * 60
# How often to poll Alertmanager while waiting on the assertions above.
_POLL_INTERVAL_SECONDS = 30


def _alertmanager_base_url() -> str | None:
    return getattr(settings, "STAGING_ALERTMANAGER_URL", None)


def _drill_webhook_url() -> str | None:
    return getattr(settings, "STAGING_DRILL_WEBHOOK_URL", None)


def _fetch_active_alerts() -> list[dict[str, Any]]:
    """Return the current Alertmanager active alerts payload.

    Uses ``/api/v2/alerts?active=true&silenced=false&inhibited=false`` so
    silenced canary runs (see README runbook note) are treated as
    "alert not active" and the assertion fails loudly rather than
    silently passing on a stale alert.
    """
    base = _alertmanager_base_url()
    if not base:
        raise RuntimeError(
            "STAGING_ALERTMANAGER_URL is not configured; the canary cannot "
            "verify the alert fired. Set it in the staging settings module."
        )
    url = base.rstrip("/") + "/api/v2/alerts?" + urllib.parse.urlencode({
        "active": "true",
        "silenced": "false",
        "inhibited": "false",
    })
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if not isinstance(payload, list):
        raise RuntimeError(f"Unexpected Alertmanager response shape: {type(payload).__name__}")
    return payload


def _match_canary_alert(alerts: list[dict[str, Any]]) -> dict[str, Any] | None:
    for alert in alerts:
        labels = alert.get("labels") or {}
        if (
            labels.get("alertname") == CANARY_ALERT_NAME
            and labels.get("action") == CANARY_ACTION
            and labels.get("entity_type") == CANARY_ENTITY_TYPE
        ):
            return alert
    return None


def _post_drill_channel(message: str) -> None:
    """Best-effort POST to the staging drill channel webhook.

    Slack-compatible ``{"text": ...}`` payload — works for Slack, Mattermost,
    and most generic incoming-webhook receivers. A drill channel that is not
    configured is logged loudly so the canary failure still leaves a trail in
    the worker logs.
    """
    webhook = _drill_webhook_url()
    if not webhook:
        logger.error(
            "Audit canary FAILED but STAGING_DRILL_WEBHOOK_URL is unset; "
            "message would have been: %s",
            message,
        )
        return
    body = json.dumps({"text": message}).encode("utf-8")
    req = urllib.request.Request(
        webhook,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        logger.exception("Failed to post audit canary failure to drill channel: %s", exc)


def _format_failure(assertion: str) -> str:
    base = (_alertmanager_base_url() or "").rstrip("/")
    link = f"{base}/#/alerts" if base else "(STAGING_ALERTMANAGER_URL unset)"
    return (
        f":rotating_light: Audit alert canary FAILED in staging.\n"
        f"Assertion: {assertion}\n"
        f"Staging Alertmanager: {link}\n"
        f"Run the full fire drill before the next prod deploy of alert "
        f"config; log this as a 'canary failure follow-up' entry in "
        f"jump/backend/ops/drill_log.md."
    )


def _report_failure(assertion: str) -> None:
    message = _format_failure(assertion)
    logger.error("audit-alert canary assertion failed: %s", assertion)
    _post_drill_channel(message)


def _poll_until(
    deadline_seconds: int,
    predicate,
    *,
    poll_interval: int = _POLL_INTERVAL_SECONDS,
) -> tuple[bool, dict[str, Any] | None]:
    """Poll Alertmanager until ``predicate(matched_alert)`` is truthy or the
    deadline elapses.

    ``matched_alert`` is the canary alert dict (or ``None`` if not present).
    Returns ``(success, last_matched_alert)``.
    """
    start = time.monotonic()
    last: dict[str, Any] | None = None
    while True:
        try:
            alerts = _fetch_active_alerts()
            last = _match_canary_alert(alerts)
        except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
            logger.warning("audit canary: Alertmanager poll failed: %s", exc)
            last = None
        if predicate(last):
            return True, last
        if time.monotonic() - start >= deadline_seconds:
            return False, last
        time.sleep(poll_interval)


@shared_task(name="apps.common.tasks.run_audit_alert_canary")
def run_audit_alert_canary() -> str:
    """Nightly staging canary that proves the warning audit alert still fires.

    Steps:

    1. Drive the warning threshold via ``force_audit_failure`` with
       ``action="canary.warning"`` / ``entity_type="CanaryEntity"``.
    2. Poll Alertmanager: assert the alert appears within 15 minutes of
       the first failure with the expected labels.
    3. Poll Alertmanager: assert the alert resolves within 10 minutes of
       the last failure.
    4. On any failed assertion, post to the staging drill channel webhook
       (never the real pager — this is staging) with the failing
       assertion and a link to the staging Alertmanager.

    Returns a short status string for the Celery result backend.
    """
    # Fail fast on misconfiguration. Without these, the canary cannot
    # verify anything and would otherwise silently waste 15 minutes
    # polling a URL that does not exist, defeating its purpose.
    if not _alertmanager_base_url():
        _report_failure(
            "STAGING_ALERTMANAGER_URL is not configured; the canary cannot "
            "verify the alert fired. Set it in the staging settings module."
        )
        return "failed:misconfigured"

    logger.info(
        "audit-alert canary: starting; emitting %d failures at %ds intervals "
        "with action=%r entity_type=%r",
        _CANARY_COUNT, _CANARY_INTERVAL_SECONDS,
        CANARY_ACTION, CANARY_ENTITY_TYPE,
    )

    # The 15-minute "alert appears" SLA is anchored to the FIRST failure,
    # not to the moment emission finishes. Emission itself takes ~12
    # minutes (24 * 30s), so if we polled only after emission we would
    # tolerate up to ~27 minutes from first failure — wide enough that
    # a real threshold-drift regression (e.g. `for: 25m`) would slip
    # past the canary. Capture the anchor BEFORE emission and run
    # emission in a background thread so polling overlaps with it.
    first_failure_at = time.monotonic()
    emission_error: dict[str, BaseException] = {}

    def _emit() -> None:
        try:
            call_command(
                "force_audit_failure",
                action=CANARY_ACTION,
                entity_type=CANARY_ENTITY_TYPE,
                count=_CANARY_COUNT,
                interval=float(_CANARY_INTERVAL_SECONDS),
                i_know_this_is_not_prod=True,
            )
        except BaseException as exc:  # noqa: BLE001
            emission_error["exc"] = exc

    emitter = threading.Thread(
        target=_emit, name="audit-canary-emitter", daemon=True
    )
    emitter.start()

    def _remaining_appear_budget() -> int:
        elapsed = time.monotonic() - first_failure_at
        return max(0, int(_APPEAR_DEADLINE_SECONDS - elapsed))

    appeared, alert = _poll_until(
        _remaining_appear_budget(),
        predicate=lambda matched: matched is not None,
    )

    # If emission crashed mid-flight, that itself is a canary failure —
    # we cannot trust an alert (or absence of one) when we did not
    # actually drive the threshold as documented.
    emitter.join(timeout=_APPEAR_DEADLINE_SECONDS)
    if "exc" in emission_error:
        _report_failure(
            f"force_audit_failure raised before emitting all failures: "
            f"{emission_error['exc']!r}"
        )
        return "failed:force_audit_failure"

    if not appeared:
        _report_failure(
            f"{CANARY_ALERT_NAME} with action={CANARY_ACTION!r}, "
            f"entity_type={CANARY_ENTITY_TYPE!r} did not appear in "
            f"Alertmanager within {_APPEAR_DEADLINE_SECONDS // 60} minutes "
            f"of the first failure."
        )
        return "failed:not_fired"

    labels = (alert or {}).get("labels") or {}
    expected_label_values = {
        "action": CANARY_ACTION,
        "entity_type": CANARY_ENTITY_TYPE,
        "severity": CANARY_SEVERITY,
    }
    for key, expected in expected_label_values.items():
        actual = labels.get(key)
        if actual != expected:
            _report_failure(
                f"{CANARY_ALERT_NAME} fired but label {key}={actual!r} "
                f"(expected {expected!r}). Full labels: {labels!r}."
            )
            return "failed:bad_labels"

    # The resolve SLA is anchored to the LAST failure. Emission ran for
    # ~12 minutes; if the emitter thread has already finished, "now" is
    # a tight upper bound on the last failure. If it has not (e.g. the
    # alert fired earlier than expected and we got here mid-emission),
    # wait it out so the rate window has something to drain from.
    emitter.join(timeout=_CANARY_COUNT * _CANARY_INTERVAL_SECONDS + 30)
    last_failure_at = time.monotonic()

    resolved, _ = _poll_until(
        _RESOLVE_DEADLINE_SECONDS,
        predicate=lambda matched: matched is None,
    )
    if not resolved:
        elapsed = int(time.monotonic() - last_failure_at)
        _report_failure(
            f"{CANARY_ALERT_NAME} with action={CANARY_ACTION!r} did not "
            f"resolve within {_RESOLVE_DEADLINE_SECONDS // 60} minutes of "
            f"the last failure ({elapsed}s elapsed). The rate window should "
            f"have drained by now; check Alertmanager and the alert rule."
        )
        return "failed:not_resolved"

    logger.info("audit-alert canary: passed (fired with correct labels, resolved on schedule)")
    return "ok"

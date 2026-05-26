"""Celery tasks for the ``common`` app.

The only tasks here are the staging audit-alert canaries. They are
registered via the Celery Beat schedule in ``jump/settings_staging.py``
**only** — never in prod settings, because the underlying
``force_audit_failure`` management command intentionally drops audit
rows.

The canaries close the gap between quarterly fire drills: they run
nightly in staging, drive each alert's threshold, and assert the
corresponding alert fires (and resolves) within the windows documented
in ``jump/backend/ops/README.md`` ("Staging canary"). Two variants ship:

- ``run_audit_alert_canary`` drives the warning threshold and asserts
  ``AuditRecordFailuresWarning`` with ``action="canary.warning"``.
- ``run_audit_alert_page_canary`` drives the page threshold and
  asserts ``AuditRecordFailuresPage`` with ``action="canary.page"``.

On any assertion failure either task posts to the drill channel webhook
(never the real pager — this is staging) with the failing assertion and
a link back to the staging Alertmanager so the on-call lead can decide
whether to run the full drill before the next prod deploy of alert
config.
"""

from __future__ import annotations

import dataclasses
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

from apps.common.metrics import audit_canary_webhook_failures_total

logger = logging.getLogger(__name__)


# How often to poll Alertmanager while waiting on the assertions below.
_POLL_INTERVAL_SECONDS = 30


@dataclasses.dataclass(frozen=True)
class _CanarySpec:
    """Parameterised canary configuration.

    One instance per alert rule the canary covers. Keeping the knobs in
    a dataclass (rather than module-level constants) lets us register a
    second nightly task for the page rule without copy-pasting the
    polling / reporting machinery and risking the two variants drifting
    apart silently — which is exactly the failure mode this canary
    exists to prevent for the alert rules themselves.
    """

    action: str
    entity_type: str
    alert_name: str
    severity: str
    # How many failures to emit and how far apart. Sized to drive the
    # alert's rule expression past its threshold for the duration of
    # its ``for:`` clause, plus a small safety margin.
    count: int
    interval_seconds: int
    # Maximum time from the first failure to the alert appearing in
    # Alertmanager. Anchored to the FIRST failure so emission time
    # itself counts against the budget — see _run_canary for why.
    appear_deadline_seconds: int
    # Maximum time from the last failure to the alert resolving.
    resolve_deadline_seconds: int


# Public aliases for the warning canary's identifying labels. The test
# suite (and any future external caller that needs to recognise "the"
# canary alert without reaching into the private spec) imports these
# directly, so they double as the public surface area of the warning
# canary's configuration. Keep them in sync with _WARNING_CANARY below.
CANARY_ALERT_NAME = "AuditRecordFailuresWarning"
CANARY_ACTION = "canary.warning"
CANARY_ENTITY_TYPE = "CanaryEntity"
CANARY_SEVERITY = "warning"


# Warning rule is rate(...[5m]) > 0 for 10m. 24 failures * 30s interval
# = ~12 min of sustained pressure, which clears the 5m rate window + 10m
# `for:` with a small safety margin. Mirrors the README "Fire drill"
# warning-variant invocation.
#
# Appear deadline: 5m rate window + 10m `for:` + 30s evaluation jitter.
# Resolve deadline: 5m rate window draining + evaluation jitter.
_WARNING_CANARY = _CanarySpec(
    action=CANARY_ACTION,
    entity_type=CANARY_ENTITY_TYPE,
    alert_name=CANARY_ALERT_NAME,
    severity=CANARY_SEVERITY,
    count=24,
    interval_seconds=30,
    appear_deadline_seconds=15 * 60,
    resolve_deadline_seconds=10 * 60,
)

# Page rule is rate(...[5m]) > 0.1 for 5m. 120 failures * 2s interval
# = ~4 min of emission at 0.5/s, which holds the 5m rate window above
# 0.1/s for the full `for: 5m` window plus margin. Mirrors the README
# "Fire drill" page-variant invocation (``--count 120 --interval 2``).
#
# Appear deadline: rate has to climb past 0.1/s (~1 min of emission)
# + 5m `for:` + 5m rate window settling + 30s evaluation jitter.
# Budget 15 min to match the warning variant; the page rule's `for:`
# is shorter so this leaves comfortable headroom without making a
# real `for: 25m` regression slip past.
#
# Resolve deadline: 5m rate window draining once emission stops +
# evaluation jitter. Same 10 min as the warning variant.
_PAGE_CANARY = _CanarySpec(
    action="canary.page",
    entity_type="CanaryEntity",
    alert_name="AuditRecordFailuresPage",
    severity="page",
    count=120,
    interval_seconds=2,
    appear_deadline_seconds=15 * 60,
    resolve_deadline_seconds=10 * 60,
)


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


def _match_canary_alert(
    alerts: list[dict[str, Any]], spec: _CanarySpec
) -> dict[str, Any] | None:
    for alert in alerts:
        labels = alert.get("labels") or {}
        if (
            labels.get("alertname") == spec.alert_name
            and labels.get("action") == spec.action
            and labels.get("entity_type") == spec.entity_type
        ):
            return alert
    return None


def _post_drill_channel(spec: _CanarySpec, message: str) -> None:
    """Best-effort POST to the staging drill channel webhook.

    Slack-compatible ``{"text": ...}`` payload — works for Slack, Mattermost,
    and most generic incoming-webhook receivers. A drill channel that is not
    configured is logged loudly so the canary failure still leaves a trail in
    the worker logs.

    If the webhook IS configured but the POST itself fails (DNS error, 5xx,
    timeout, wrong URL), we additionally bump the
    ``audit_canary_webhook_failures_total`` Prometheus counter. The
    alerting stack already scrapes ``/api/v1/metrics``, so this counter
    is a secondary escalation path that survives even when the primary
    (webhook) channel is broken — a real canary failure cannot then be
    silently swallowed by a webhook outage.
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
        audit_canary_webhook_failures_total.labels(
            alert_name=spec.alert_name, severity=spec.severity
        ).inc()
        logger.exception(
            "Failed to post audit canary failure to drill channel "
            "(alert_name=%s, severity=%s); incremented "
            "audit_canary_webhook_failures_total so the scrape-based "
            "alerting stack still surfaces this canary failure: %s",
            spec.alert_name, spec.severity, exc,
        )


def _format_failure(spec: _CanarySpec, assertion: str) -> str:
    base = (_alertmanager_base_url() or "").rstrip("/")
    link = f"{base}/#/alerts" if base else "(STAGING_ALERTMANAGER_URL unset)"
    return (
        f":rotating_light: Audit alert canary FAILED in staging "
        f"({spec.alert_name}, severity={spec.severity}).\n"
        f"Assertion: {assertion}\n"
        f"Staging Alertmanager: {link}\n"
        f"Run the full fire drill before the next prod deploy of alert "
        f"config; log this as a 'canary failure follow-up' entry in "
        f"jump/backend/ops/drill_log.md."
    )


def _report_failure(spec: _CanarySpec, assertion: str) -> None:
    message = _format_failure(spec, assertion)
    logger.error(
        "audit-alert canary assertion failed (%s): %s", spec.alert_name, assertion
    )
    _post_drill_channel(spec, message)


def _poll_until(
    deadline_seconds: int,
    predicate,
    spec: _CanarySpec,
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
            last = _match_canary_alert(alerts, spec)
        except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
            logger.warning("audit canary: Alertmanager poll failed: %s", exc)
            last = None
        if predicate(last):
            return True, last
        if time.monotonic() - start >= deadline_seconds:
            return False, last
        time.sleep(poll_interval)


def _run_canary(spec: _CanarySpec) -> str:
    """Drive ``spec``'s threshold and assert the alert fires + resolves.

    Shared body for both the warning and page nightly canaries. See the
    module docstring and ``_CanarySpec`` for why these are parameterised
    rather than duplicated.

    Returns a short status string for the Celery result backend.
    """
    # Fail fast on misconfiguration. Without these, the canary cannot
    # verify anything and would otherwise silently waste 15 minutes
    # polling a URL that does not exist, defeating its purpose.
    if not _alertmanager_base_url():
        _report_failure(
            spec,
            "STAGING_ALERTMANAGER_URL is not configured; the canary cannot "
            "verify the alert fired. Set it in the staging settings module.",
        )
        return "failed:misconfigured"

    logger.info(
        "audit-alert canary: starting %s; emitting %d failures at %ds intervals "
        "with action=%r entity_type=%r",
        spec.alert_name, spec.count, spec.interval_seconds,
        spec.action, spec.entity_type,
    )

    # The "alert appears" SLA is anchored to the FIRST failure, not to
    # the moment emission finishes. Emission itself can take several
    # minutes, so if we polled only after emission we would tolerate a
    # much wider window — wide enough that a real threshold-drift
    # regression (e.g. `for: 25m`) could slip past the canary. Capture
    # the anchor BEFORE emission and run emission in a background
    # thread so polling overlaps with it.
    first_failure_at = time.monotonic()
    emission_error: dict[str, BaseException] = {}

    def _emit() -> None:
        try:
            call_command(
                "force_audit_failure",
                action=spec.action,
                entity_type=spec.entity_type,
                count=spec.count,
                interval=float(spec.interval_seconds),
                i_know_this_is_not_prod=True,
            )
        except BaseException as exc:  # noqa: BLE001
            emission_error["exc"] = exc

    emitter = threading.Thread(
        target=_emit, name=f"audit-canary-emitter-{spec.severity}", daemon=True
    )
    emitter.start()

    def _remaining_appear_budget() -> int:
        elapsed = time.monotonic() - first_failure_at
        return max(0, int(spec.appear_deadline_seconds - elapsed))

    appeared, alert = _poll_until(
        _remaining_appear_budget(),
        predicate=lambda matched: matched is not None,
        spec=spec,
    )

    # If emission crashed mid-flight, that itself is a canary failure —
    # we cannot trust an alert (or absence of one) when we did not
    # actually drive the threshold as documented.
    emitter.join(timeout=spec.appear_deadline_seconds)
    if "exc" in emission_error:
        _report_failure(
            spec,
            f"force_audit_failure raised before emitting all failures: "
            f"{emission_error['exc']!r}",
        )
        return "failed:force_audit_failure"

    if not appeared:
        _report_failure(
            spec,
            f"{spec.alert_name} with action={spec.action!r}, "
            f"entity_type={spec.entity_type!r} did not appear in "
            f"Alertmanager within {spec.appear_deadline_seconds // 60} minutes "
            f"of the first failure.",
        )
        return "failed:not_fired"

    labels = (alert or {}).get("labels") or {}
    expected_label_values = {
        "action": spec.action,
        "entity_type": spec.entity_type,
        "severity": spec.severity,
    }
    for key, expected in expected_label_values.items():
        actual = labels.get(key)
        if actual != expected:
            _report_failure(
                spec,
                f"{spec.alert_name} fired but label {key}={actual!r} "
                f"(expected {expected!r}). Full labels: {labels!r}.",
            )
            return "failed:bad_labels"

    # The resolve SLA is anchored to the LAST failure. Emission ran for
    # ~count*interval seconds; if the emitter thread has already
    # finished, "now" is a tight upper bound on the last failure. If it
    # has not (e.g. the alert fired earlier than expected and we got
    # here mid-emission), wait it out so the rate window has something
    # to drain from.
    emitter.join(timeout=spec.count * spec.interval_seconds + 30)
    last_failure_at = time.monotonic()

    resolved, _ = _poll_until(
        spec.resolve_deadline_seconds,
        predicate=lambda matched: matched is None,
        spec=spec,
    )
    if not resolved:
        elapsed = int(time.monotonic() - last_failure_at)
        _report_failure(
            spec,
            f"{spec.alert_name} with action={spec.action!r} did not "
            f"resolve within {spec.resolve_deadline_seconds // 60} minutes "
            f"of the last failure ({elapsed}s elapsed). The rate window "
            f"should have drained by now; check Alertmanager and the "
            f"alert rule.",
        )
        return "failed:not_resolved"

    logger.info(
        "audit-alert canary: %s passed (fired with correct labels, resolved on schedule)",
        spec.alert_name,
    )
    return "ok"


@shared_task(name="apps.common.tasks.run_audit_alert_canary")
def run_audit_alert_canary() -> str:
    """Nightly staging canary that proves the warning audit alert still fires.

    See ``_run_canary`` and the module docstring for details. Drives
    the warning threshold via ``force_audit_failure`` with
    ``action="canary.warning"`` / ``entity_type="CanaryEntity"`` and
    asserts ``AuditRecordFailuresWarning`` appears + resolves within
    the documented windows.
    """
    return _run_canary(_WARNING_CANARY)


@shared_task(name="apps.common.tasks.run_audit_alert_page_canary")
def run_audit_alert_page_canary() -> str:
    """Nightly staging canary that proves the page audit alert still fires.

    See ``_run_canary`` and the module docstring for details. Drives
    the page threshold via ``force_audit_failure`` with
    ``action="canary.page"`` / ``entity_type="CanaryEntity"`` and
    asserts ``AuditRecordFailuresPage`` appears + resolves within the
    documented windows.

    Page-severity alerts in prod route to the on-call pager. This
    canary task uses ``action="canary.page"`` so staging Alertmanager
    routing can be configured to send the matching alert to the drill
    channel instead — that routing MUST be verified before this Beat
    entry is enabled (see ``ops/README.md`` → "Staging canary").
    """
    return _run_canary(_PAGE_CANARY)

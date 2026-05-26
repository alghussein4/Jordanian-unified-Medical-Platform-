"""Contract test for ``RoutingCheckHeartbeatWatchdogAbsent`` in
``ops/prometheus/audit_alerts.yml``.

The generic label / runbook lints already cover label shape and runbook
URL hygiene. What they do *not* enforce is the operational contract
this alert exists for: it must reference the *same* counter the
watchdog actually increments, with the *same* ``service`` selector the
scrape job emits, and with a lookback window comfortably larger than
the watchdog's Beat cadence so a single missed run doesn't page.

If any of those drift (counter renamed, ``service=`` typo, window
tightened below ~3x cadence) ``absent()`` / ``increase() == 0`` would
silently stop detecting a dead watchdog with no other test failing —
exactly the failure mode the watchdog itself was built to prevent.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from django.test import SimpleTestCase

from apps.common import metrics, tasks
from jump import settings_staging

RULE_FILE = (
    Path(tasks.__file__).resolve().parents[2]
    / "ops" / "prometheus" / "audit_alerts.yml"
)

ALERT_NAME = "RoutingCheckHeartbeatWatchdogAbsent"
WATCHDOG_COUNTER_NAME = "routing_check_heartbeat_watchdog_runs_total"
BEAT_ENTRY_KEY = "audit-canary-routing-check-heartbeat"


def _load_rule() -> dict:
    doc = yaml.safe_load(RULE_FILE.read_text(encoding="utf-8")) or {}
    for group in doc.get("groups") or []:
        for rule in group.get("rules") or []:
            if rule.get("alert") == ALERT_NAME:
                return rule
    raise AssertionError(
        f"Alert {ALERT_NAME!r} not found in {RULE_FILE}. If it was "
        f"renamed, update this test to mirror the new name (or the "
        f"watchdog liveness alert was dropped entirely, which is its "
        f"own incident)."
    )


def _watchdog_counter_name_from_code() -> str:
    """Walk the Counter object in apps.common.metrics to find its
    Prometheus metric name. We don't trust the Python attribute name
    because someone could rename the attribute and leave the metric
    name (the thing Prometheus and the alert see) intact, or vice
    versa — only the metric name matters for the alert contract."""
    counter = getattr(metrics, WATCHDOG_COUNTER_NAME)
    samples = list(counter.collect())
    assert samples, (
        f"Could not collect samples from {WATCHDOG_COUNTER_NAME}; "
        f"prometheus_client API may have changed."
    )
    # Counter is exposed as <name>_total; metric.name strips the _total.
    base = samples[0].name
    return base if base.endswith("_total") else f"{base}_total"


def _beat_cadence_seconds() -> int:
    """The watchdog Beat entry is ``crontab(minute=37)`` → hourly."""
    entry = settings_staging.CELERY_BEAT_SCHEDULE[BEAT_ENTRY_KEY]
    schedule = entry["schedule"]
    # celery's crontab exposes a .remaining_estimate-ish API, but for
    # the fixed "minute=N every hour" case we know the cadence is 3600s.
    # Pin that explicitly so a future change to e.g. ``minute="*/15"``
    # forces a deliberate update here rather than silently passing.
    minute = getattr(schedule, "_orig_minute", None) or getattr(
        schedule, "minute", None
    )
    assert minute in ("37", {37}, [37]) or str(minute) == "37", (
        f"Watchdog Beat cadence changed (minute={minute!r}); update "
        f"this test and re-check the alert's lookback window against "
        f"the new cadence."
    )
    return 3600


_DURATION_RE = re.compile(r"\[(\d+)([smhd])\]")
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def _lookback_seconds(expr: str) -> int:
    """Extract the smallest range-vector window from a PromQL expr."""
    matches = _DURATION_RE.findall(expr)
    assert matches, (
        f"No range-vector window found in expression: {expr!r}. The "
        f"watchdog alert relies on increase(...[Xh]) to detect a "
        f"stalled counter — without a window it can't fire."
    )
    return min(int(n) * _UNIT_SECONDS[u] for n, u in matches)


class RoutingCheckWatchdogAbsentAlertContractTests(SimpleTestCase):
    """Pin the operational contract of ``RoutingCheckHeartbeatWatchdogAbsent``."""

    def setUp(self) -> None:
        self.rule = _load_rule()
        self.expr = self.rule.get("expr") or ""
        self.assertTrue(
            self.expr,
            msg=f"Alert {ALERT_NAME!r} has an empty expr; nothing to assert on.",
        )

    def test_expression_references_the_watchdog_counter_the_code_emits(self):
        """The alert must name the *same* counter the watchdog
        increments. A rename on either side breaks absent()."""
        emitted = _watchdog_counter_name_from_code()
        self.assertIn(
            emitted,
            self.expr,
            msg=(
                f"Alert {ALERT_NAME!r} expression does not reference "
                f"{emitted!r}, the counter the watchdog actually "
                f"increments. The alert is watching a metric nothing "
                f"emits — absent() will fire forever (or, worse, the "
                f"alert is watching a different metric and will never "
                f"fire when the watchdog dies). Keep the rule's "
                f"metric name and apps.common.metrics in lockstep."
            ),
        )

    def test_expression_uses_the_scrape_job_service_label(self):
        """The ``service=`` selector must match the scrape job's
        ``service`` label, or the selector matches nothing and
        absent() fires permanently."""
        # The scrape config pins service="jump-backend" for the
        # jump-backend-audit-metrics job; the rule must select the same.
        self.assertRegex(
            self.expr,
            r'service\s*=\s*"jump-backend"',
            msg=(
                f"Alert {ALERT_NAME!r} expression is missing "
                f'service="jump-backend" selector. The scrape job '
                f"labels samples with service=jump-backend, so a "
                f"different (or missing) selector will not match the "
                f"watchdog's samples — absent() will fire even when "
                f"the watchdog is healthy."
            ),
        )

    def test_lookback_window_is_at_least_three_times_beat_cadence(self):
        """Window must be >= ~3x cadence so one transient missed run
        does not page; ~2 consecutive missed runs do."""
        cadence = _beat_cadence_seconds()
        window = _lookback_seconds(self.expr)
        min_required = 3 * cadence
        self.assertGreaterEqual(
            window,
            min_required,
            msg=(
                f"Alert {ALERT_NAME!r} lookback window is {window}s, "
                f"but the watchdog Beat cadence is {cadence}s — the "
                f"window must be at least {min_required}s (~3x "
                f"cadence) so a single missed run from a scrape blip "
                f"does not page. Tightening it (e.g. to 30m on an "
                f"hourly task) turns every blip into a false page."
            ),
        )

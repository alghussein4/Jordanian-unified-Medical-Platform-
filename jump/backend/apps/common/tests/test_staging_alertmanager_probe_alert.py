"""Contract test for ``StagingAlertmanagerProbeWebhookFailing`` in
``ops/prometheus/audit_alerts.yml``.

The generic label / runbook lints already cover label shape and runbook
URL hygiene. What they do *not* enforce is the operational contract
this alert exists for: it must reference the *same* counter the staging
Alertmanager uptime probe actually increments, with the *same*
``service`` selector the scrape job emits, and it must fire on ANY
increase (the probe failing to post is by definition rare — it needs
both Alertmanager and the drill webhook to be down together — so a
single climb is worth paging on).

If any of those drift (counter renamed, ``service=`` typo, the
comparison loosened away from "any increase") the rule would silently
stop surfacing the worst-case correlated outage with no other test
failing — exactly the fallback this counter exists to make real.

This mirrors ``test_routing_check_watchdog_alert.py``, which pins the
analogous contract for the watchdog-liveness alert.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from django.test import SimpleTestCase

from apps.common import metrics, tasks

RULE_FILE = (
    Path(tasks.__file__).resolve().parents[2]
    / "ops" / "prometheus" / "audit_alerts.yml"
)

ALERT_NAME = "StagingAlertmanagerProbeWebhookFailing"
PROBE_WEBHOOK_COUNTER_ATTR = "staging_alertmanager_probe_webhook_failures_total"

# The (severity, service, component) tuple the rule must carry. service /
# component mirror the scrape job's labels (so the selector matches the
# probe's samples); severity=page because a correlated "Alertmanager down
# AND drill webhook broken" outage is page-worthy, not a drill event.
EXPECTED_LABELS = {
    "severity": "page",
    "service": "jump-backend",
    "component": "audit-trail",
}

# Probe Beat cadence is ``crontab(minute="*/15")`` → every 15 minutes.
PROBE_CADENCE_SECONDS = 15 * 60


def _load_rule() -> dict:
    doc = yaml.safe_load(RULE_FILE.read_text(encoding="utf-8")) or {}
    for group in doc.get("groups") or []:
        for rule in group.get("rules") or []:
            if rule.get("alert") == ALERT_NAME:
                return rule
    raise AssertionError(
        f"Alert {ALERT_NAME!r} not found in {RULE_FILE}. If it was "
        f"renamed, update this test to mirror the new name (or the "
        f"probe-webhook fallback alert was dropped entirely, which "
        f"leaves the worst-case correlated outage unmonitored)."
    )


def _probe_webhook_counter_name_from_code() -> str:
    """Walk the Counter object in apps.common.metrics to find its
    Prometheus metric name. We don't trust the Python attribute name
    because someone could rename the attribute and leave the metric
    name (the thing Prometheus and the alert see) intact, or vice
    versa — only the metric name matters for the alert contract."""
    counter = getattr(metrics, PROBE_WEBHOOK_COUNTER_ATTR)
    samples = list(counter.collect())
    assert samples, (
        f"Could not collect samples from {PROBE_WEBHOOK_COUNTER_ATTR}; "
        f"prometheus_client API may have changed."
    )
    # Counter is exposed as <name>_total; metric.name strips the _total.
    base = samples[0].name
    return base if base.endswith("_total") else f"{base}_total"


_DURATION_RE = re.compile(r"\[(\d+)([smhd])\]")
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}


def _lookback_seconds(expr: str) -> int:
    """Extract the smallest range-vector window from a PromQL expr."""
    matches = _DURATION_RE.findall(expr)
    assert matches, (
        f"No range-vector window found in expression: {expr!r}. The "
        f"alert relies on increase(...[Xh]) to detect a climbing "
        f"counter — without a window it can't fire."
    )
    return min(int(n) * _UNIT_SECONDS[u] for n, u in matches)


class StagingAlertmanagerProbeWebhookAlertContractTests(SimpleTestCase):
    """Pin the operational contract of ``StagingAlertmanagerProbeWebhookFailing``."""

    def setUp(self) -> None:
        self.rule = _load_rule()
        self.expr = self.rule.get("expr") or ""
        self.assertTrue(
            self.expr,
            msg=f"Alert {ALERT_NAME!r} has an empty expr; nothing to assert on.",
        )

    def test_expression_references_the_probe_counter_the_code_emits(self):
        """The alert must name the *same* counter the probe increments.
        A rename on either side means the alert watches a metric nothing
        emits and the fallback silently disappears."""
        emitted = _probe_webhook_counter_name_from_code()
        self.assertIn(
            emitted,
            self.expr,
            msg=(
                f"Alert {ALERT_NAME!r} expression does not reference "
                f"{emitted!r}, the counter the probe actually "
                f"increments when its drill-channel post fails. The "
                f"alert is watching a metric nothing emits — it will "
                f"never fire when the worst-case correlated outage "
                f"happens. Keep the rule's metric name and "
                f"apps.common.metrics in lockstep."
            ),
        )

    def test_expression_uses_the_scrape_job_service_label(self):
        """The ``service=`` selector must match the scrape job's
        ``service`` label, or the selector matches nothing and the
        alert never fires."""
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
                f"probe's samples — the alert will never fire."
            ),
        )

    def test_expression_fires_on_any_increase(self):
        """The probe failing to post is rare enough that ANY climb is
        worth paging on — the expr must be an increase()-over-a-window
        compared ``> 0``, not a rate threshold that would swallow a
        slow trickle of failures."""
        self.assertIn(
            "increase(",
            self.expr,
            msg=(
                f"Alert {ALERT_NAME!r} must use increase() so a single "
                f"webhook-post failure surfaces; a rate(...) threshold "
                f"could let an isolated failure fall below the bar and "
                f"never page."
            ),
        )
        self.assertRegex(
            self.expr,
            r">\s*0\b",
            msg=(
                f"Alert {ALERT_NAME!r} must compare > 0 so ANY increase "
                f"in the counter pages. A higher threshold would let "
                f"the rare-but-critical correlated outage go unreported."
            ),
        )

    def test_lookback_window_reliably_catches_a_single_increment(self):
        """A counter only advances on a probe run (every 15m), so the
        window must span at least a couple of probe intervals for
        increase() to reliably catch a single bump — but stay short
        enough that this stays a responsive "starts climbing" alert,
        not a day-long smear."""
        window = _lookback_seconds(self.expr)
        min_required = 2 * PROBE_CADENCE_SECONDS
        max_allowed = 6 * 3600
        self.assertGreaterEqual(
            window,
            min_required,
            msg=(
                f"Alert {ALERT_NAME!r} lookback window is {window}s, "
                f"but the probe only runs every {PROBE_CADENCE_SECONDS}s "
                f"— a window under {min_required}s (~2x cadence) may "
                f"miss a single increment between scrapes and never "
                f"fire."
            ),
        )
        self.assertLessEqual(
            window,
            max_allowed,
            msg=(
                f"Alert {ALERT_NAME!r} lookback window is {window}s; a "
                f"window longer than {max_allowed}s makes this a slow "
                f"smear rather than a responsive 'counter starts "
                f"climbing' page."
            ),
        )

    def test_rule_labels_match_what_the_probe_emits(self):
        """The rule's (severity, service, component) label set must
        match the scrape labels the probe's samples carry (service /
        component) and the page severity the correlated-outage event
        warrants. A drift here mirrors the canary label-parity tests:
        the rule lints clean but routes/severity silently diverge."""
        actual = dict(self.rule.get("labels") or {})
        for key, want in EXPECTED_LABELS.items():
            with self.subTest(label=key):
                self.assertIn(
                    key,
                    actual,
                    msg=(
                        f"Rule {ALERT_NAME!r} is missing required label "
                        f"{key!r}. The probe's samples carry service / "
                        f"component from the scrape job, and severity "
                        f"drives routing — a missing label silently "
                        f"misroutes the page."
                    ),
                )
                self.assertEqual(
                    actual[key],
                    want,
                    msg=(
                        f"Rule {ALERT_NAME!r} has label {key}="
                        f"{actual[key]!r}, expected {key}={want!r}. "
                        f"Update the rule (or this test) so the alert's "
                        f"labels stay in lockstep with what the probe "
                        f"emits and how the page must route."
                    ),
                )

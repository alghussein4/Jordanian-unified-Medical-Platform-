"""Unit tests for ``apps.common.tasks.run_metrics_scrape_canary``.

This canary proves the *scrape deadman* alert (``MetricsScrapeFailing``)
still fires: it deliberately makes the staging ``/api/v1/metrics`` scrape
fail for ~15 minutes (via the staging-only failure injection in
``apps.common.scrape_canary`` + ``MetricsView``), asserts the alert
appears in Alertmanager, restores the scrape, and asserts it resolves.

Like the audit canary, a regression in its assertion logic would be
invisible until either a real scrape outage went un-alerted or a canary
failure failed to reach the drill channel. These tests cover each
documented outcome plus the conformance between the Prometheus rule file
and the spec the canary mirrors. All HTTP I/O, ``time.sleep`` /
``time.monotonic`` and the arm/disarm cache writes are mocked so the
suite runs in milliseconds regardless of the real 15-20 minute deadlines.
"""

from __future__ import annotations

import json
import urllib.error
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase, override_settings

import yaml

from apps.common import tasks
from apps.common.scrape_canary import (
    arm_scrape_failure,
    disarm_scrape_failure,
    is_scrape_failure_armed,
)
from apps.common.tasks import run_metrics_scrape_canary

ALERTMANAGER_URL = "https://alertmanager.staging.example.test"
WEBHOOK_URL = "https://chat.staging.example.test/hook/abc"
PROMETHEUS_URL = "https://prom.staging.example.test"


def _scrape_alert(
    *,
    severity: str = tasks.SCRAPE_CANARY_SEVERITY,
    alertname: str = tasks.SCRAPE_CANARY_ALERT_NAME,
) -> dict:
    return {
        "labels": {
            "alertname": alertname,
            "severity": severity,
            "service": "jump-backend",
            "component": "audit-trail",
        },
    }


class _FakeResponse:
    def __init__(self, body: bytes = b"") -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *_exc) -> bool:
        return False


class _FakeClock:
    """Monotonically increasing fake clock; each call advances by ``step``."""

    def __init__(self, step: float = 10.0) -> None:
        self._t = 0.0
        self._step = step

    def monotonic(self) -> float:
        self._t += self._step
        return self._t


def _prom_up_payload(value: str = "1", job: str = tasks.SCRAPE_CANARY_JOB) -> dict:
    return {
        "status": "success",
        "data": {
            "resultType": "vector",
            "result": [
                {
                    "metric": {"__name__": "up", "job": job, "instance": "x:9100"},
                    "value": [1716_000_000.0, value],
                }
            ],
        },
    }


def _build_urlopen(alert_sequence, webhook_calls, *, webhook_error=None, prom_sequence=None):
    """Fake ``urlopen`` covering Alertmanager, Prometheus and webhook calls.

    Mirrors the audit-canary test harness: Alertmanager GETs consume
    ``alert_sequence`` (a list of alert dicts or an Exception to raise,
    last entry reused once exhausted); Prometheus ``/api/v1/query`` GETs
    consume ``prom_sequence`` (None means "no Prometheus call expected");
    everything else is the drill webhook POST.
    """
    state = {"alert_i": 0, "prom_i": 0}

    def fake_urlopen(req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else req
        if "/api/v2/alerts" in url:
            idx = min(state["alert_i"], len(alert_sequence) - 1)
            state["alert_i"] += 1
            item = alert_sequence[idx]
            if isinstance(item, BaseException):
                raise item
            return _FakeResponse(json.dumps(item).encode("utf-8"))
        if "/api/v1/query" in url:
            if prom_sequence is None:
                raise AssertionError(
                    f"Unexpected Prometheus call when prom_sequence is None: {url}"
                )
            idx = min(state["prom_i"], len(prom_sequence) - 1)
            state["prom_i"] += 1
            item = prom_sequence[idx]
            if isinstance(item, BaseException):
                raise item
            return _FakeResponse(json.dumps(item).encode("utf-8"))
        webhook_calls.append({
            "url": url,
            "body": json.loads(req.data.decode("utf-8")),
        })
        if webhook_error is not None:
            raise webhook_error
        return _FakeResponse(b"")

    return fake_urlopen


@override_settings(
    STAGING_ALERTMANAGER_URL=ALERTMANAGER_URL,
    STAGING_DRILL_WEBHOOK_URL=WEBHOOK_URL,
    METRICS_SCRAPE_CANARY_ENABLED=True,
)
class RunMetricsScrapeCanaryTests(SimpleTestCase):
    """Behaviour of ``run_metrics_scrape_canary`` under each outcome."""

    def setUp(self) -> None:
        clock = _FakeClock(step=10.0)
        # arm/disarm are mocked so the suite never touches the real cache
        # and so we can assert the finally-disarm guarantee directly.
        self.arm_mock = MagicMock()
        self.disarm_mock = MagicMock()
        patches = [
            patch("apps.common.tasks.time.sleep", lambda *_a, **_k: None),
            patch("apps.common.tasks.time.monotonic", clock.monotonic),
            patch("apps.common.tasks.arm_scrape_failure", self.arm_mock),
            patch("apps.common.tasks.disarm_scrape_failure", self.disarm_mock),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.webhook_calls: list[dict] = []

    def _install_urlopen(self, alert_sequence, **kw) -> None:
        p = patch(
            "apps.common.tasks.urllib.request.urlopen",
            new=_build_urlopen(alert_sequence, self.webhook_calls, **kw),
        )
        p.start()
        self.addCleanup(p.stop)

    # (a) Happy path: alert fires then resolves; scrape always disarmed.
    def test_happy_path_returns_ok_and_disarms(self) -> None:
        self._install_urlopen([[_scrape_alert()], []])

        result = run_metrics_scrape_canary()

        self.assertEqual(result, "ok")
        self.assertEqual(self.webhook_calls, [])
        self.arm_mock.assert_called_once()
        self.disarm_mock.assert_called_once()

    # (b) Alert never appears → fail and name the deadman.
    def test_alert_never_appears_posts_failure(self) -> None:
        self._install_urlopen([[]])

        result = run_metrics_scrape_canary()

        self.assertEqual(result, "failed:not_fired")
        self.assertEqual(len(self.webhook_calls), 1)
        msg = self.webhook_calls[0]["body"]["text"]
        self.assertIn(tasks.SCRAPE_CANARY_ALERT_NAME, msg)
        self.assertIn("did not appear", msg)
        self.assertIn(ALERTMANAGER_URL, msg)
        # The scrape must be restored even though the assertion failed.
        self.disarm_mock.assert_called_once()

    # (c) Alert appears with wrong severity → bad_labels.
    def test_alert_with_wrong_severity_posts_failure(self) -> None:
        self._install_urlopen([[_scrape_alert(severity="critical")]])

        result = run_metrics_scrape_canary()

        self.assertEqual(result, "failed:bad_labels")
        self.assertEqual(len(self.webhook_calls), 1)
        msg = self.webhook_calls[0]["body"]["text"]
        self.assertIn("severity=", msg)
        self.assertIn("'critical'", msg)
        self.assertIn("'warning'", msg)
        self.disarm_mock.assert_called_once()

    # (d) Alert appears but never resolves.
    def test_alert_never_resolves_posts_failure(self) -> None:
        self._install_urlopen([[_scrape_alert()]])

        result = run_metrics_scrape_canary()

        self.assertEqual(result, "failed:not_resolved")
        self.assertEqual(len(self.webhook_calls), 1)
        msg = self.webhook_calls[0]["body"]["text"]
        self.assertIn("resolve", msg)
        self.assertIn(tasks.SCRAPE_CANARY_ALERT_NAME, msg)
        self.disarm_mock.assert_called_once()

    # (e) Alertmanager unreachable → must NOT be read as "resolved".
    def test_alertmanager_unreachable_is_treated_as_failure(self) -> None:
        self._install_urlopen([urllib.error.URLError("connection refused")])

        result = run_metrics_scrape_canary()

        self.assertEqual(result, "failed:not_fired")
        self.assertEqual(len(self.webhook_calls), 1)
        self.assertIn("did not appear", self.webhook_calls[0]["body"]["text"])
        self.disarm_mock.assert_called_once()

    # (e′) Alertmanager URL unset → fail fast before arming.
    @override_settings(STAGING_ALERTMANAGER_URL=None)
    def test_alertmanager_url_unset_fails_fast_without_arming(self) -> None:
        self._install_urlopen([[]])

        result = run_metrics_scrape_canary()

        self.assertEqual(result, "failed:misconfigured")
        self.assertEqual(len(self.webhook_calls), 1)
        self.assertIn("STAGING_ALERTMANAGER_URL", self.webhook_calls[0]["body"]["text"])
        # Never armed → never needs disarming.
        self.arm_mock.assert_not_called()

    # (disabled) Injection master switch off → fail fast, never arm.
    @override_settings(METRICS_SCRAPE_CANARY_ENABLED=False)
    def test_injection_disabled_fails_fast_without_arming(self) -> None:
        self._install_urlopen([[]])

        result = run_metrics_scrape_canary()

        self.assertEqual(result, "failed:disabled")
        self.assertEqual(len(self.webhook_calls), 1)
        self.assertIn(
            "METRICS_SCRAPE_CANARY_ENABLED", self.webhook_calls[0]["body"]["text"]
        )
        self.arm_mock.assert_not_called()

    # (g) Pre-arm scrape-health check: target already down → fail fast,
    # never arm (refuse to stack the canary on a possibly-real outage).
    @override_settings(STAGING_PROMETHEUS_URL=PROMETHEUS_URL)
    def test_target_already_down_fails_fast_without_arming(self) -> None:
        self._install_urlopen([[]], prom_sequence=[_prom_up_payload(value="0")])

        result = run_metrics_scrape_canary()

        self.assertEqual(result, "failed:scrape_target_down")
        self.assertEqual(len(self.webhook_calls), 1)
        msg = self.webhook_calls[0]["body"]["text"]
        self.assertIn(tasks.SCRAPE_CANARY_JOB, msg)
        self.arm_mock.assert_not_called()

    # (g′) Prometheus unreachable during pre-check → fail fast, no arm.
    @override_settings(STAGING_PROMETHEUS_URL=PROMETHEUS_URL)
    def test_prometheus_unreachable_pre_check_fails_fast(self) -> None:
        self._install_urlopen(
            [[]], prom_sequence=[urllib.error.URLError("connection refused")]
        )

        result = run_metrics_scrape_canary()

        self.assertEqual(result, "failed:scrape_target_down")
        self.assertEqual(len(self.webhook_calls), 1)
        self.assertIn("Prometheus", self.webhook_calls[0]["body"]["text"])
        self.arm_mock.assert_not_called()

    # (g″) Pre-check healthy (up=1) → happy path preserved with arming.
    @override_settings(STAGING_PROMETHEUS_URL=PROMETHEUS_URL)
    def test_healthy_pre_check_preserves_happy_path(self) -> None:
        self._install_urlopen(
            [[_scrape_alert()], []],
            prom_sequence=[_prom_up_payload(value="1")],
        )

        result = run_metrics_scrape_canary()

        self.assertEqual(result, "ok")
        self.assertEqual(self.webhook_calls, [])
        self.arm_mock.assert_called_once()
        self.disarm_mock.assert_called_once()

    # (f) Drill webhook unset → failure still leaves a log trail.
    @override_settings(STAGING_DRILL_WEBHOOK_URL=None)
    def test_drill_webhook_unset_logs_failure(self) -> None:
        self._install_urlopen([[]])

        with self.assertLogs("apps.common.tasks", level="ERROR") as cm:
            result = run_metrics_scrape_canary()

        self.assertEqual(result, "failed:not_fired")
        self.assertEqual(self.webhook_calls, [])
        joined = "\n".join(cm.output)
        self.assertIn("did not appear", joined)
        self.assertIn("STAGING_DRILL_WEBHOOK_URL is unset", joined)
        self.disarm_mock.assert_called_once()

    # (f′) Webhook POST failure bumps the shared escalation counter so a
    # real canary failure survives a broken webhook.
    def test_webhook_post_failure_increments_counter(self) -> None:
        from apps.common import metrics

        counter = metrics.audit_canary_webhook_failures_total.labels(
            alert_name=tasks.SCRAPE_CANARY_ALERT_NAME,
            severity=tasks.SCRAPE_CANARY_SEVERITY,
        )
        before = counter._value.get()
        self._install_urlopen(
            [[]], webhook_error=urllib.error.URLError("connection refused")
        )

        result = run_metrics_scrape_canary()

        self.assertEqual(result, "failed:not_fired")
        self.assertEqual(len(self.webhook_calls), 1)
        self.assertEqual(counter._value.get() - before, 1.0)
        self.disarm_mock.assert_called_once()


class MetricsScrapeRuleConformanceTests(SimpleTestCase):
    """Fail loudly if the rule file and the scrape canary spec diverge."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        with tasks.RULE_FILE_PATH.open("r", encoding="utf-8") as fh:
            doc = yaml.safe_load(fh)
        cls.rules_by_name = {
            rule["alert"]: rule
            for group in doc.get("groups", [])
            for rule in group.get("rules", [])
            if "alert" in rule
        }

    def test_alert_name_present_in_rule_file(self) -> None:
        self.assertIn(
            tasks.SCRAPE_CANARY_ALERT_NAME, self.rules_by_name,
            "Scrape canary asserts on an alert missing from the rule file; "
            "did MetricsScrapeFailing get renamed?",
        )

    def test_severity_matches_rule_file(self) -> None:
        rule = self.rules_by_name[tasks.SCRAPE_CANARY_ALERT_NAME]
        self.assertEqual(
            (rule.get("labels") or {}).get("severity"),
            tasks.SCRAPE_CANARY_SEVERITY,
        )

    def test_for_window_and_job_match_rule_file(self) -> None:
        spec = tasks._METRICS_SCRAPE_CANARY
        rule = self.rules_by_name[spec.alert_name]
        self.assertEqual(
            tasks._parse_prom_duration(rule["for"]), spec.for_seconds,
            "`for:` drift between rule file and scrape canary spec.",
        )
        window_match = tasks._RANGE_WINDOW_RE.search(rule["expr"])
        self.assertIsNotNone(window_match)
        self.assertEqual(
            tasks._parse_prom_duration(window_match.group(1)),
            spec.window_seconds,
            "Lookback-window drift between rule file and scrape canary spec.",
        )
        job_match = tasks._UP_JOB_RE.search(rule["expr"])
        self.assertIsNotNone(job_match)
        self.assertEqual(
            job_match.group(1), spec.job,
            "Scrape-job drift between rule file and scrape canary spec.",
        )

    def test_appear_deadline_within_target_window(self) -> None:
        # Task #87 targets a ~15-20 minute appear budget. The deadline is
        # window + for + safety; guard it so a future safety bump cannot
        # silently widen the canary past its stated SLA (which would let a
        # real `for:`/window regression slip through).
        deadline = tasks._METRICS_SCRAPE_CANARY.appear_deadline_seconds
        self.assertGreaterEqual(deadline, 15 * 60)
        self.assertLessEqual(deadline, 20 * 60)


@override_settings(
    METRICS_SCRAPE_TOKEN=None,
    # Pin to an in-process cache so the test exercises the real
    # arm/disarm code path without depending on a running Redis.
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class MetricsViewScrapeCanaryInjectionTest(TestCase):
    """The armed failure injection makes a loopback scrape return 404 —
    but only when METRICS_SCRAPE_CANARY_ENABLED is set."""

    def setUp(self) -> None:
        self.client = Client()
        self.addCleanup(disarm_scrape_failure)
        self.addCleanup(cache.clear)

    @override_settings(METRICS_SCRAPE_CANARY_ENABLED=True)
    def test_armed_injection_makes_loopback_scrape_404(self) -> None:
        # Loopback would normally be allowed (see test_metrics_access).
        disarm_scrape_failure()
        self.assertEqual(
            self.client.get("/api/v1/metrics", REMOTE_ADDR="127.0.0.1").status_code,
            200,
        )
        arm_scrape_failure(60)
        self.assertTrue(is_scrape_failure_armed())
        self.assertEqual(
            self.client.get("/api/v1/metrics", REMOTE_ADDR="127.0.0.1").status_code,
            404,
        )
        disarm_scrape_failure()
        self.assertEqual(
            self.client.get("/api/v1/metrics", REMOTE_ADDR="127.0.0.1").status_code,
            200,
        )

    @override_settings(METRICS_SCRAPE_CANARY_ENABLED=False)
    def test_armed_flag_is_inert_when_injection_disabled(self) -> None:
        # Prod-inertness: even with the cache flag armed, a disabled
        # injection must never blind the scrape.
        arm_scrape_failure(60)
        self.assertFalse(is_scrape_failure_armed())
        self.assertEqual(
            self.client.get("/api/v1/metrics", REMOTE_ADDR="127.0.0.1").status_code,
            200,
        )

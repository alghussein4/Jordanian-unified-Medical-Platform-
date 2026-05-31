"""Tests for the staging metrics-scraper check-in probe.

The probe (``apps.common.tasks.probe_staging_metrics_scraper``) closes the
loop the Prometheus deadman rules (MetricsScrapeAbsent / MetricsScrapeFailing)
leave open: those rules fire when Prometheus stops successfully scraping
``/api/v1/metrics`` (the "missed check-in" signal), but when the scrape
recovers they simply stop firing, so ops is left to infer from the absence
of a new page that the scraper came back. The probe posts a distinct
"check-ins RESUMED (was silent for ~X)" message on the first successful
check-in after a streak that crossed the threshold.

These tests pin the contract that matters operationally:

- Transient single-run misses do NOT post (no on-call noise from a scrape
  blip).
- A sustained outage posts exactly once when the consecutive-miss streak
  first crosses the configured threshold, then re-posts at a bounded
  cadence (every N additional misses) rather than per-run.
- A successful check-in resets the streak.
- The first success after a streak that crossed the threshold posts a
  distinct RESUMED message; a streak that never crossed the threshold
  resumes silently.
- The RESUMED message is worded distinctly from the missed-check-in
  message and from the Alertmanager / Prometheus / canary messages, and
  reports the silent-window length derived from streak × cadence.
- A correlated "scraper silent AND drill webhook broken" outage still
  bumps the fallback counter.
- The check-in criterion mirrors the two deadman shapes (absent vs.
  failing) and treats an unreachable Prometheus / unset URL as a miss.
"""

from __future__ import annotations

import urllib.error
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

# The probe tracks consecutive misses in the Django cache. In prod /
# staging that is Redis; in tests we swap to local-memory so the suite
# doesn't depend on a live Redis instance.
_LOCMEM_CACHE = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "metrics-scraper-probe-tests",
    }
}

from apps.common import tasks
from apps.common.metrics import (
    staging_metrics_scraper_probe_webhook_failures_total,
)


@override_settings(
    STAGING_PROMETHEUS_URL="https://prom.staging.example.com",
    STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
    STAGING_METRICS_SCRAPER_PROBE_FAILURE_THRESHOLD=3,
    CACHES=_LOCMEM_CACHE,
)
class ProbeStagingMetricsScraperTests(SimpleTestCase):
    def setUp(self):
        cache.delete(tasks._METRICS_SCRAPER_PROBE_FAILURE_STREAK_CACHE_KEY)

    def tearDown(self):
        cache.delete(tasks._METRICS_SCRAPER_PROBE_FAILURE_STREAK_CACHE_KEY)

    def _miss_checkin(self):
        return patch.object(
            tasks,
            "_probe_metrics_scraper_checkin",
            side_effect=urllib.error.URLError("boom"),
        )

    def _checkin_ok(self):
        return patch.object(
            tasks, "_probe_metrics_scraper_checkin", return_value=None
        )

    def test_single_miss_does_not_post(self):
        with self._miss_checkin(), patch.object(
            tasks, "_post_metrics_scraper_probe_failure"
        ) as post:
            result = tasks.probe_staging_metrics_scraper()
        self.assertEqual(result, "failed:streak=1")
        post.assert_not_called()

    def test_posts_only_when_streak_crosses_threshold(self):
        with self._miss_checkin(), patch.object(
            tasks, "_post_metrics_scraper_probe_failure"
        ) as post:
            r1 = tasks.probe_staging_metrics_scraper()
            r2 = tasks.probe_staging_metrics_scraper()
            r3 = tasks.probe_staging_metrics_scraper()
        self.assertEqual(r1, "failed:streak=1")
        self.assertEqual(r2, "failed:streak=2")
        self.assertEqual(r3, "failed:posted:streak=3")
        self.assertEqual(post.call_count, 1)
        streak_arg, threshold_arg, _err = post.call_args.args
        self.assertEqual(streak_arg, 3)
        self.assertEqual(threshold_arg, 3)

    def test_reposts_at_bounded_cadence_during_sustained_outage(self):
        """A multi-day outage must not produce per-run drill-channel posts.
        With threshold=3 we expect a post on the 3rd, 6th, 9th, ... missed
        runs only — bounded volume regardless of outage length."""
        with self._miss_checkin(), patch.object(
            tasks, "_post_metrics_scraper_probe_failure"
        ) as post:
            for _ in range(9):
                tasks.probe_staging_metrics_scraper()
        self.assertEqual(post.call_count, 3)
        streaks = [call.args[0] for call in post.call_args_list]
        self.assertEqual(streaks, [3, 6, 9])

    def test_success_resets_streak(self):
        with self._miss_checkin():
            tasks.probe_staging_metrics_scraper()
            tasks.probe_staging_metrics_scraper()
        with self._checkin_ok():
            ok_result = tasks.probe_staging_metrics_scraper()
        self.assertEqual(ok_result, "ok")
        # Streak is reset, so the next miss starts at 1 — NOT at 3, which
        # would have wrongly posted on a single isolated miss after a
        # recovery.
        with self._miss_checkin(), patch.object(
            tasks, "_post_metrics_scraper_probe_failure"
        ) as post:
            after = tasks.probe_staging_metrics_scraper()
        self.assertEqual(after, "failed:streak=1")
        post.assert_not_called()

    def test_resume_posts_after_streak_that_crossed_threshold(self):
        """First check-in after a streak that crossed the threshold must
        post a distinct resume message — closing the loop on the deadman
        alert and the earlier missed-check-in post."""
        with self._miss_checkin():
            for _ in range(3):
                tasks.probe_staging_metrics_scraper()
        with self._checkin_ok(), patch.object(
            tasks, "_post_metrics_scraper_probe_recovery"
        ) as recovery:
            result = tasks.probe_staging_metrics_scraper()
        self.assertEqual(result, "ok:resumed:streak=3")
        recovery.assert_called_once()
        streak_arg, threshold_arg = recovery.call_args.args
        self.assertEqual(streak_arg, 3)
        self.assertEqual(threshold_arg, 3)

    def test_resume_is_posted_only_once(self):
        """A second consecutive check-in must NOT re-post resume — the
        streak was already cleared by the first success."""
        with self._miss_checkin():
            for _ in range(3):
                tasks.probe_staging_metrics_scraper()
        with self._checkin_ok(), patch.object(
            tasks, "_post_metrics_scraper_probe_recovery"
        ) as recovery:
            first = tasks.probe_staging_metrics_scraper()
            second = tasks.probe_staging_metrics_scraper()
        self.assertEqual(first, "ok:resumed:streak=3")
        self.assertEqual(second, "ok")
        recovery.assert_called_once()

    def test_transient_blip_resumes_silently(self):
        """A streak that never crossed the threshold must resume without
        any resume post — no on-call noise from a single scrape blip."""
        with self._miss_checkin():
            tasks.probe_staging_metrics_scraper()
            tasks.probe_staging_metrics_scraper()
        with self._checkin_ok(), patch.object(
            tasks, "_post_metrics_scraper_probe_recovery"
        ) as recovery:
            result = tasks.probe_staging_metrics_scraper()
        self.assertEqual(result, "ok")
        recovery.assert_not_called()

    def test_clean_success_does_not_post_resume(self):
        """A check-in with no prior miss streak must stay a plain ok."""
        with self._checkin_ok(), patch.object(
            tasks, "_post_metrics_scraper_probe_recovery"
        ) as recovery:
            result = tasks.probe_staging_metrics_scraper()
        self.assertEqual(result, "ok")
        recovery.assert_not_called()

    @override_settings(STAGING_PROMETHEUS_URL=None)
    def test_unconfigured_prometheus_url_counts_as_missed_checkin(self):
        """A missing STAGING_PROMETHEUS_URL is treated as a missed
        check-in (we cannot prove the scraper checked in) rather than a
        no-op success, so a misconfigured staging deployment surfaces in
        the drill channel after the same threshold as a real outage."""
        with patch.object(
            tasks, "_post_metrics_scraper_probe_failure"
        ) as post:
            for _ in range(3):
                last = tasks.probe_staging_metrics_scraper()
        self.assertEqual(last, "failed:posted:streak=3")
        post.assert_called_once()


@override_settings(
    STAGING_PROMETHEUS_URL="https://prom.staging.example.com",
    STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
    STAGING_METRICS_SCRAPER_PROBE_FAILURE_THRESHOLD=3,
    STAGING_METRICS_SCRAPER_PROBE_CADENCE_SECONDS=5 * 60,
    CACHES=_LOCMEM_CACHE,
)
class ProbeMessageTests(SimpleTestCase):
    """The probe's messages must be DISTINCT from the Alertmanager-probe,
    Prometheus-probe, canary, and routing-check messages, and the resume
    message distinct from the missed-check-in one — that distinction is the
    whole point of a dedicated scraper probe. A future refactor that
    accidentally reused another message's wording would re-introduce the
    "which thing is actually down / did it come back?" ambiguity."""

    def setUp(self):
        cache.delete(tasks._METRICS_SCRAPER_PROBE_FAILURE_STREAK_CACHE_KEY)

    def tearDown(self):
        cache.delete(tasks._METRICS_SCRAPER_PROBE_FAILURE_STREAK_CACHE_KEY)

    @staticmethod
    def _capturing_urlopen(captured: dict[str, str]):
        def fake_urlopen(req, timeout=10):
            captured["body"] = req.data.decode("utf-8")

            class _Resp:
                def __enter__(self_inner):
                    return self_inner

                def __exit__(self_inner, *a):
                    return False

                def read(self_inner):
                    return b""

            return _Resp()

        return fake_urlopen

    def test_missed_checkin_message_is_distinct_and_scraper_specific(self):
        captured: dict[str, str] = {}
        with patch.object(
            tasks,
            "_probe_metrics_scraper_checkin",
            side_effect=urllib.error.URLError("dns failure"),
        ), patch.object(
            tasks.urllib.request,
            "urlopen",
            side_effect=self._capturing_urlopen(captured),
        ):
            for _ in range(3):
                tasks.probe_staging_metrics_scraper()

        body = captured["body"]
        self.assertIn("metrics scraper MISSED CHECK-IN", body)
        self.assertNotIn("Prometheus dependency UNAVAILABLE", body)
        self.assertNotIn("Alertmanager dependency UNAVAILABLE", body)
        self.assertNotIn("Audit alert canary FAILED", body)
        # Surfaces the streak count + underlying symptom so on-call can
        # tell whether this is the first crossing or a continuing outage.
        self.assertIn("3 consecutive probes", body)
        self.assertIn("dns failure", body)

    def test_resume_message_is_distinct_and_reports_silent_length(self):
        captured: dict[str, str] = {}
        # Drive a 3-miss streak (crosses the threshold), then check in.
        with patch.object(
            tasks,
            "_probe_metrics_scraper_checkin",
            side_effect=urllib.error.URLError("dns failure"),
        ), patch.object(
            tasks.urllib.request,
            "urlopen",
            side_effect=self._capturing_urlopen(captured),
        ):
            for _ in range(3):
                tasks.probe_staging_metrics_scraper()
        with patch.object(
            tasks, "_probe_metrics_scraper_checkin", return_value=None
        ), patch.object(
            tasks.urllib.request,
            "urlopen",
            side_effect=self._capturing_urlopen(captured),
        ):
            tasks.probe_staging_metrics_scraper()

        body = captured["body"]
        # Distinct headline from BOTH the missed-check-in post and the
        # Alertmanager / Prometheus recovery / canary success. (The body
        # may *reference* the earlier missed-check-in post to close the
        # loop, but its headline keyword is RESUMED.)
        self.assertIn("metrics scraper check-ins RESUMED", body)
        self.assertNotIn(
            ":rotating_light: Staging metrics scraper MISSED CHECK-IN", body
        )
        self.assertNotIn("Prometheus dependency RECOVERED", body)
        self.assertNotIn("Alertmanager dependency RECOVERED", body)
        # Reports silent length derived from streak (3) × cadence (5m)
        # = ~15 minutes, so on-call can gauge how long it was silent.
        self.assertIn("was silent for ~15 minutes", body)


@override_settings(
    STAGING_PROMETHEUS_URL="https://prom.staging.example.com",
    STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
    STAGING_METRICS_SCRAPER_PROBE_FAILURE_THRESHOLD=3,
    CACHES=_LOCMEM_CACHE,
)
class ProbeWebhookOutageMetricTests(SimpleTestCase):
    """When the drill webhook is itself broken AT THE SAME TIME as the
    scraper is silent, the probe's primary escalation channel is
    unavailable. The fallback counter is the breadcrumb a remote-write /
    federated store can still surface — pin that wiring."""

    def setUp(self):
        cache.delete(tasks._METRICS_SCRAPER_PROBE_FAILURE_STREAK_CACHE_KEY)

    def tearDown(self):
        cache.delete(tasks._METRICS_SCRAPER_PROBE_FAILURE_STREAK_CACHE_KEY)

    def _counter_value(self):
        return staging_metrics_scraper_probe_webhook_failures_total._value.get()

    def test_webhook_post_failure_bumps_counter(self):
        before = self._counter_value()
        with patch.object(
            tasks,
            "_probe_metrics_scraper_checkin",
            side_effect=urllib.error.URLError("boom"),
        ), patch.object(
            tasks.urllib.request,
            "urlopen",
            side_effect=urllib.error.URLError("webhook down"),
        ):
            for _ in range(3):
                tasks.probe_staging_metrics_scraper()
        after = self._counter_value()
        self.assertEqual(after - before, 1)


def _resp(body: bytes):
    """Build a context-manager-style fake urllib response with ``body``."""

    class _Resp:
        def __enter__(self_inner):
            return self_inner

        def __exit__(self_inner, *a):
            return False

        def read(self_inner):
            return body

    return _Resp()


def _query_result(*values: str) -> bytes:
    """Encode a Prometheus instant-query success payload.

    Each entry in ``values`` becomes one result series with that ``up``
    sample value (``"1"`` / ``"0"``). No entries → an empty result set
    (the "absent" shape).
    """
    import json

    result = [
        {"metric": {"job": "jump-backend-audit-metrics"}, "value": [0, v]}
        for v in values
    ]
    return json.dumps(
        {"status": "success", "data": {"resultType": "vector", "result": result}}
    ).encode("utf-8")


@override_settings(
    STAGING_PROMETHEUS_URL="https://prom.staging.example.com",
    STAGING_METRICS_SCRAPER_PROBE_LOOKBACK_SECONDS=15 * 60,
)
class ProbeMetricsScraperCheckinContractTests(SimpleTestCase):
    """The check-in criterion is "at least one successful scrape in the
    lookback window". An unset URL, an unreachable Prometheus, a
    non-success response, no ``up`` series at all (absent), or ``up`` that
    has been 0 for the whole window (failing) must all be treated as a
    missed check-in — mirroring the two deadman shapes — while at least
    one ``up==1`` is a check-in."""

    @override_settings(STAGING_PROMETHEUS_URL=None)
    def test_unset_url_raises(self):
        with self.assertRaises(RuntimeError):
            tasks._probe_metrics_scraper_checkin()

    def test_prometheus_unreachable_raises(self):
        with patch.object(
            tasks.urllib.request,
            "urlopen",
            side_effect=urllib.error.URLError("connection refused"),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                tasks._probe_metrics_scraper_checkin()
        self.assertIn("unreachable", str(ctx.exception))

    def test_non_success_status_raises(self):
        with patch.object(
            tasks.urllib.request,
            "urlopen",
            return_value=_resp(b'{"status":"error","errorType":"bad"}'),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                tasks._probe_metrics_scraper_checkin()
        self.assertIn("non-success", str(ctx.exception))

    def test_absent_up_series_raises_absent_shape(self):
        with patch.object(
            tasks.urllib.request, "urlopen", return_value=_resp(_query_result())
        ):
            with self.assertRaises(RuntimeError) as ctx:
                tasks._probe_metrics_scraper_checkin()
        self.assertIn("No `up` series", str(ctx.exception))

    def test_all_scrapes_failing_raises_failing_shape(self):
        with patch.object(
            tasks.urllib.request,
            "urlopen",
            return_value=_resp(_query_result("0")),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                tasks._probe_metrics_scraper_checkin()
        self.assertIn("every scrape", str(ctx.exception))

    def test_at_least_one_successful_scrape_is_a_checkin(self):
        with patch.object(
            tasks.urllib.request,
            "urlopen",
            return_value=_resp(_query_result("0", "1")),
        ):
            tasks._probe_metrics_scraper_checkin()  # must not raise

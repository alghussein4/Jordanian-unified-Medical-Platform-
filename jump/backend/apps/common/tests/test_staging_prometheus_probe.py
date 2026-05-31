"""Tests for the staging Prometheus uptime probe.

The probe (``apps.common.tasks.probe_staging_prometheus``) closes the
gap left by the nightly canary's "scrape target down" pre-check: that
pre-check only runs at the canary cadence, so a dead staging Prometheus
*server* (not the scrape target) between canary runs would go unnoticed
for up to 24 hours — during which the entire scrape-based escalation
stack is blind because every counter the alert rules depend on stops
being collected.

These tests pin the contract that matters operationally:

- Transient single-run failures do NOT post (no on-call noise from a
  network blip).
- A sustained outage posts exactly once when the consecutive-failure
  streak first crosses the configured threshold, then re-posts at a
  bounded cadence (every N additional consecutive failures) rather
  than per-run.
- A successful probe resets the streak.
- The escalation message is worded distinctly from the Alertmanager /
  canary / routing-check messages, so on-call can tell which failure
  mode is happening at a glance.
- A correlated "Prometheus down AND drill webhook broken" outage still
  bumps the fallback Prometheus counter.
"""

from __future__ import annotations

import urllib.error
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

# The probe tracks consecutive failures in the Django cache. In prod /
# staging that is Redis; in tests we swap to local-memory so the suite
# doesn't depend on a live Redis instance.
_LOCMEM_CACHE = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "prometheus-probe-tests",
    }
}

from apps.common import tasks
from apps.common.metrics import (
    staging_prometheus_probe_webhook_failures_total,
)


@override_settings(
    STAGING_PROMETHEUS_URL="https://prom.staging.example.com",
    STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
    STAGING_PROMETHEUS_PROBE_FAILURE_THRESHOLD=3,
    CACHES=_LOCMEM_CACHE,
)
class ProbeStagingPrometheusTests(SimpleTestCase):
    def setUp(self):
        cache.delete(tasks._PROMETHEUS_PROBE_FAILURE_STREAK_CACHE_KEY)

    def tearDown(self):
        cache.delete(tasks._PROMETHEUS_PROBE_FAILURE_STREAK_CACHE_KEY)

    def _fail_probe(self):
        return patch.object(
            tasks,
            "_probe_prometheus_health",
            side_effect=urllib.error.URLError("boom"),
        )

    def _succeed_probe(self):
        return patch.object(tasks, "_probe_prometheus_health", return_value=None)

    def test_single_failure_does_not_post(self):
        with self._fail_probe(), patch.object(
            tasks, "_post_prometheus_probe_failure"
        ) as post:
            result = tasks.probe_staging_prometheus()
        self.assertEqual(result, "failed:streak=1")
        post.assert_not_called()

    def test_posts_only_when_streak_crosses_threshold(self):
        with self._fail_probe(), patch.object(
            tasks, "_post_prometheus_probe_failure"
        ) as post:
            r1 = tasks.probe_staging_prometheus()
            r2 = tasks.probe_staging_prometheus()
            r3 = tasks.probe_staging_prometheus()
        self.assertEqual(r1, "failed:streak=1")
        self.assertEqual(r2, "failed:streak=2")
        self.assertEqual(r3, "failed:posted:streak=3")
        self.assertEqual(post.call_count, 1)
        streak_arg, threshold_arg, _err = post.call_args.args
        self.assertEqual(streak_arg, 3)
        self.assertEqual(threshold_arg, 3)

    def test_reposts_at_bounded_cadence_during_sustained_outage(self):
        """A multi-day outage must not produce per-run drill-channel posts.
        With threshold=3 we expect a post on the 3rd, 6th, 9th, ... failed
        runs only — bounded volume regardless of outage length."""
        with self._fail_probe(), patch.object(
            tasks, "_post_prometheus_probe_failure"
        ) as post:
            for _ in range(9):
                tasks.probe_staging_prometheus()
        self.assertEqual(post.call_count, 3)
        streaks = [call.args[0] for call in post.call_args_list]
        self.assertEqual(streaks, [3, 6, 9])

    def test_success_resets_streak(self):
        with self._fail_probe():
            tasks.probe_staging_prometheus()
            tasks.probe_staging_prometheus()
        with self._succeed_probe():
            ok_result = tasks.probe_staging_prometheus()
        self.assertEqual(ok_result, "ok")
        # Streak is reset, so the next failure starts at 1 — NOT at 3,
        # which would have wrongly posted on a single isolated failure
        # after a recovery.
        with self._fail_probe(), patch.object(
            tasks, "_post_prometheus_probe_failure"
        ) as post:
            after = tasks.probe_staging_prometheus()
        self.assertEqual(after, "failed:streak=1")
        post.assert_not_called()

    def test_recovery_posts_after_streak_that_crossed_threshold(self):
        """First success after a streak that crossed the threshold must
        post a distinct recovery message — closing the loop on the
        earlier dependency-unavailable post."""
        with self._fail_probe():
            for _ in range(3):
                tasks.probe_staging_prometheus()
        with self._succeed_probe(), patch.object(
            tasks, "_post_prometheus_probe_recovery"
        ) as recovery:
            result = tasks.probe_staging_prometheus()
        self.assertEqual(result, "ok:recovered:streak=3")
        recovery.assert_called_once()
        streak_arg, threshold_arg = recovery.call_args.args
        self.assertEqual(streak_arg, 3)
        self.assertEqual(threshold_arg, 3)

    def test_recovery_is_posted_only_once(self):
        """A second consecutive success must NOT re-post recovery — the
        streak was already cleared by the first success."""
        with self._fail_probe():
            for _ in range(3):
                tasks.probe_staging_prometheus()
        with self._succeed_probe(), patch.object(
            tasks, "_post_prometheus_probe_recovery"
        ) as recovery:
            first = tasks.probe_staging_prometheus()
            second = tasks.probe_staging_prometheus()
        self.assertEqual(first, "ok:recovered:streak=3")
        self.assertEqual(second, "ok")
        recovery.assert_called_once()

    def test_transient_blip_recovers_silently(self):
        """A streak that never crossed the threshold must recover without
        any recovery post — no on-call noise from a single blip."""
        with self._fail_probe():
            tasks.probe_staging_prometheus()
            tasks.probe_staging_prometheus()
        with self._succeed_probe(), patch.object(
            tasks, "_post_prometheus_probe_recovery"
        ) as recovery:
            result = tasks.probe_staging_prometheus()
        self.assertEqual(result, "ok")
        recovery.assert_not_called()

    def test_clean_success_does_not_post_recovery(self):
        """A success with no prior failure streak must stay a plain ok."""
        with self._succeed_probe(), patch.object(
            tasks, "_post_prometheus_probe_recovery"
        ) as recovery:
            result = tasks.probe_staging_prometheus()
        self.assertEqual(result, "ok")
        recovery.assert_not_called()

    @override_settings(STAGING_PROMETHEUS_URL=None)
    def test_unconfigured_prometheus_url_counts_as_probe_failure(self):
        """A missing STAGING_PROMETHEUS_URL is treated as "dependency
        unavailable" (it IS unavailable from this worker's perspective)
        rather than a no-op success, so a misconfigured staging
        deployment surfaces in the drill channel after the same
        threshold as a real outage."""
        with patch.object(tasks, "_post_prometheus_probe_failure") as post:
            for _ in range(3):
                last = tasks.probe_staging_prometheus()
        self.assertEqual(last, "failed:posted:streak=3")
        post.assert_called_once()


@override_settings(
    STAGING_PROMETHEUS_URL="https://prom.staging.example.com",
    STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
    STAGING_PROMETHEUS_PROBE_FAILURE_THRESHOLD=3,
    CACHES=_LOCMEM_CACHE,
)
class ProbeFailureMessageTests(SimpleTestCase):
    """The probe's message must be DISTINCT from the Alertmanager-probe,
    canary, and routing-check messages — that distinction is the whole
    point of having a dedicated Prometheus probe. A future refactor that
    accidentally reused another message's wording would silently
    re-introduce the "which dependency is actually down?" ambiguity."""

    def setUp(self):
        cache.delete(tasks._PROMETHEUS_PROBE_FAILURE_STREAK_CACHE_KEY)

    def tearDown(self):
        cache.delete(tasks._PROMETHEUS_PROBE_FAILURE_STREAK_CACHE_KEY)

    def test_probe_message_is_distinct_and_prometheus_specific(self):
        captured: dict[str, str] = {}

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

        with patch.object(
            tasks,
            "_probe_prometheus_health",
            side_effect=urllib.error.URLError("dns failure"),
        ), patch.object(tasks.urllib.request, "urlopen", side_effect=fake_urlopen):
            for _ in range(3):
                tasks.probe_staging_prometheus()

        body = captured["body"]
        # Prometheus-specific keyword, NOT the Alertmanager-probe /
        # canary / routing-check wording.
        self.assertIn("Prometheus dependency UNAVAILABLE", body)
        self.assertNotIn("Alertmanager dependency UNAVAILABLE", body)
        self.assertNotIn("Audit alert canary FAILED", body)
        self.assertNotIn("ROUTING regression", body)
        # Surfaces the streak count + underlying error so on-call can
        # tell whether this is the first crossing or a continuing
        # outage and what the network-level symptom is.
        self.assertIn("3 consecutive probes", body)
        self.assertIn("dns failure", body)

    def test_recovery_message_is_distinct_and_reports_outage_length(self):
        captured: dict[str, str] = {}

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

        # Drive a 3-failure streak (crosses the threshold), then succeed.
        with patch.object(
            tasks,
            "_probe_prometheus_health",
            side_effect=urllib.error.URLError("dns failure"),
        ), patch.object(tasks.urllib.request, "urlopen", side_effect=fake_urlopen):
            for _ in range(3):
                tasks.probe_staging_prometheus()
        with patch.object(
            tasks, "_probe_prometheus_health", return_value=None
        ), patch.object(tasks.urllib.request, "urlopen", side_effect=fake_urlopen):
            tasks.probe_staging_prometheus()

        body = captured["body"]
        # Distinct headline from BOTH the unavailable post and the
        # Alertmanager recovery / canary success. (The body may
        # *reference* the earlier UNAVAILABLE post to close the loop, but
        # its headline keyword is RECOVERED.)
        self.assertIn("Prometheus dependency RECOVERED", body)
        self.assertNotIn(
            ":rotating_light: Staging Prometheus dependency UNAVAILABLE", body
        )
        self.assertNotIn("Alertmanager dependency RECOVERED", body)
        self.assertNotIn("Audit alert canary FAILED", body)
        # Reports outage length derived from streak (3) × cadence (5m)
        # = ~15 minutes, so on-call can gauge how long it was down.
        self.assertIn("was down for ~15 minutes", body)


@override_settings(
    STAGING_PROMETHEUS_URL="https://prom.staging.example.com",
    STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
    STAGING_PROMETHEUS_PROBE_FAILURE_THRESHOLD=3,
    CACHES=_LOCMEM_CACHE,
)
class ProbeWebhookOutageMetricTests(SimpleTestCase):
    """When the drill webhook is itself broken AT THE SAME TIME as
    Prometheus, the probe's primary escalation channel is unavailable.
    The fallback Prometheus counter is the breadcrumb a remote-write /
    federated store can still surface — pin that wiring."""

    def setUp(self):
        cache.delete(tasks._PROMETHEUS_PROBE_FAILURE_STREAK_CACHE_KEY)

    def tearDown(self):
        cache.delete(tasks._PROMETHEUS_PROBE_FAILURE_STREAK_CACHE_KEY)

    def _counter_value(self):
        # ``_value.get()`` works for both single-process and multiproc
        # backends in tests where PROMETHEUS_MULTIPROC_DIR is unset.
        return staging_prometheus_probe_webhook_failures_total._value.get()

    def test_webhook_post_failure_bumps_counter(self):
        before = self._counter_value()
        with patch.object(
            tasks,
            "_probe_prometheus_health",
            side_effect=urllib.error.URLError("boom"),
        ), patch.object(
            tasks.urllib.request,
            "urlopen",
            side_effect=urllib.error.URLError("webhook down"),
        ):
            for _ in range(3):
                tasks.probe_staging_prometheus()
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


def _url_routed_urlopen(routes: dict[str, object]):
    """Return a fake ``urlopen`` that dispatches by URL substring.

    ``routes`` maps a substring (e.g. ``"/-/ready"``) to either a fake
    response object or an exception instance to raise. The first
    matching substring wins, so order the dict from most- to least-
    specific. ``_http_get_prometheus`` passes a ``urllib.request.Request``,
    so we read ``.full_url`` to route.
    """

    def _fake(req, timeout=10):
        url = getattr(req, "full_url", req)
        for needle, outcome in routes.items():
            if needle in url:
                if isinstance(outcome, BaseException):
                    raise outcome
                return outcome
        raise AssertionError(f"unexpected probe URL: {url!r}")

    return _fake


_QUERY_OK = b'{"status":"success","data":{"resultType":"vector","result":[]}}'


@override_settings(STAGING_PROMETHEUS_URL="https://prom.staging.example.com")
class ProbePrometheusHealthContractTests(SimpleTestCase):
    """The probe's success criterion is liveness AND readiness AND a
    working query engine. An unset URL, any non-2xx / network error, or
    a Prometheus that is "half up" (alive but not ready, or alive+ready
    but unable to answer a trivial query) must all be treated as
    "dependency unavailable" — treating a half-up Prometheus as healthy
    would let a partial outage silently pass while rule evaluation is
    suspended, which is the exact blind spot this probe removes."""

    @override_settings(STAGING_PROMETHEUS_URL=None)
    def test_unset_url_raises(self):
        with self.assertRaises(RuntimeError):
            tasks._probe_prometheus_health()

    def test_liveness_non_2xx_raises(self):
        # urllib raises HTTPError (a URLError subclass) for non-2xx. A
        # bare liveness failure propagates unwrapped.
        with patch.object(
            tasks.urllib.request,
            "urlopen",
            side_effect=urllib.error.HTTPError(
                "https://prom.staging.example.com/-/healthy",
                503, "Service Unavailable", {}, None,
            ),
        ):
            with self.assertRaises(urllib.error.HTTPError):
                tasks._probe_prometheus_health()

    def test_alive_but_not_ready_raises_with_symptom(self):
        """/-/healthy passes but /-/ready 503s → "up but NOT READY"."""
        routes = {
            "/-/ready": urllib.error.HTTPError(
                "https://prom.staging.example.com/-/ready",
                503, "Service Unavailable", {}, None,
            ),
            "/-/healthy": _resp(b"Prometheus is Healthy.\n"),
        }
        with patch.object(
            tasks.urllib.request, "urlopen",
            side_effect=_url_routed_urlopen(routes),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                tasks._probe_prometheus_health()
        self.assertIn("NOT READY", str(ctx.exception))

    def test_ready_but_query_engine_errors_raises_with_symptom(self):
        """Both health endpoints pass but the query call errors → query
        engine symptom (wedged TSDB)."""
        routes = {
            "/api/v1/query": urllib.error.HTTPError(
                "https://prom.staging.example.com/api/v1/query",
                422, "Unprocessable Entity", {}, None,
            ),
            "/-/ready": _resp(b"Prometheus is Ready.\n"),
            "/-/healthy": _resp(b"Prometheus is Healthy.\n"),
        }
        with patch.object(
            tasks.urllib.request, "urlopen",
            side_effect=_url_routed_urlopen(routes),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                tasks._probe_prometheus_health()
        self.assertIn("QUERY ENGINE", str(ctx.exception))

    def test_query_non_success_status_raises(self):
        """Query returns 200 but status!="success" → still a failure."""
        routes = {
            "/api/v1/query": _resp(b'{"status":"error","errorType":"bad"}'),
            "/-/ready": _resp(b"Prometheus is Ready.\n"),
            "/-/healthy": _resp(b"Prometheus is Healthy.\n"),
        }
        with patch.object(
            tasks.urllib.request, "urlopen",
            side_effect=_url_routed_urlopen(routes),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                tasks._probe_prometheus_health()
        self.assertIn("non-success", str(ctx.exception))

    def test_all_checks_pass_succeeds(self):
        routes = {
            "/api/v1/query": _resp(_QUERY_OK),
            "/-/ready": _resp(b"Prometheus is Ready.\n"),
            "/-/healthy": _resp(b"Prometheus is Healthy.\n"),
        }
        with patch.object(
            tasks.urllib.request, "urlopen",
            side_effect=_url_routed_urlopen(routes),
        ):
            tasks._probe_prometheus_health()  # must not raise

"""Tests for the staging Alertmanager uptime probe.

The probe (``apps.common.tasks.probe_staging_alertmanager``) is the
ONE escalation surface for "staging Alertmanager itself is down" — a
failure mode that would otherwise fan out as three duplicated drill-
channel posts per night (warning canary + page canary + routing
check), all with their own message wording, for one root cause.

These tests pin the contract that matters operationally:

- Transient single-run failures do NOT post (no on-call noise from a
  network blip).
- A sustained outage posts exactly once when the consecutive-failure
  streak first crosses the configured threshold, then re-posts at a
  bounded cadence (every N additional consecutive failures) rather
  than per-run.
- A successful probe resets the streak.
- The escalation message is worded distinctly from the canary /
  routing-check messages, so on-call can tell which failure mode is
  happening at a glance.
- A correlated "Alertmanager down AND drill webhook broken" outage
  still bumps the Prometheus counter that scrape-based alerting can
  see.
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
        "LOCATION": "probe-tests",
    }
}

from apps.common import tasks
from apps.common.metrics import (
    staging_alertmanager_probe_webhook_failures_total,
)


@override_settings(
    STAGING_ALERTMANAGER_URL="https://am.staging.example.com",
    STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
    STAGING_ALERTMANAGER_PROBE_FAILURE_THRESHOLD=3,
    CACHES=_LOCMEM_CACHE,
)
class ProbeStagingAlertmanagerTests(SimpleTestCase):
    def setUp(self):
        cache.delete(tasks._PROBE_FAILURE_STREAK_CACHE_KEY)

    def tearDown(self):
        cache.delete(tasks._PROBE_FAILURE_STREAK_CACHE_KEY)

    def _fail_probe(self):
        return patch.object(
            tasks,
            "_probe_alertmanager_status",
            side_effect=urllib.error.URLError("boom"),
        )

    def _succeed_probe(self):
        return patch.object(tasks, "_probe_alertmanager_status", return_value=None)

    def test_single_failure_does_not_post(self):
        with self._fail_probe(), patch.object(
            tasks, "_post_probe_failure"
        ) as post:
            result = tasks.probe_staging_alertmanager()
        self.assertEqual(result, "failed:streak=1")
        post.assert_not_called()

    def test_posts_only_when_streak_crosses_threshold(self):
        with self._fail_probe(), patch.object(
            tasks, "_post_probe_failure"
        ) as post:
            r1 = tasks.probe_staging_alertmanager()
            r2 = tasks.probe_staging_alertmanager()
            r3 = tasks.probe_staging_alertmanager()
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
            tasks, "_post_probe_failure"
        ) as post:
            for _ in range(9):
                tasks.probe_staging_alertmanager()
        self.assertEqual(post.call_count, 3)
        streaks = [call.args[0] for call in post.call_args_list]
        self.assertEqual(streaks, [3, 6, 9])

    def test_success_resets_streak(self):
        with self._fail_probe():
            tasks.probe_staging_alertmanager()
            tasks.probe_staging_alertmanager()
        with self._succeed_probe():
            ok_result = tasks.probe_staging_alertmanager()
        self.assertEqual(ok_result, "ok")
        # Streak is reset, so the next failure starts at 1 — NOT at 3,
        # which would have wrongly posted on a single isolated failure
        # after a recovery.
        with self._fail_probe(), patch.object(
            tasks, "_post_probe_failure"
        ) as post:
            after = tasks.probe_staging_alertmanager()
        self.assertEqual(after, "failed:streak=1")
        post.assert_not_called()

    def test_recovery_posts_after_streak_that_crossed_threshold(self):
        """First success after a streak that crossed the threshold must
        post a distinct recovery message — closing the loop on the
        earlier dependency-unavailable post."""
        with self._fail_probe():
            for _ in range(3):
                tasks.probe_staging_alertmanager()
        with self._succeed_probe(), patch.object(
            tasks, "_post_probe_recovery"
        ) as recovery:
            result = tasks.probe_staging_alertmanager()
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
                tasks.probe_staging_alertmanager()
        with self._succeed_probe(), patch.object(
            tasks, "_post_probe_recovery"
        ) as recovery:
            first = tasks.probe_staging_alertmanager()
            second = tasks.probe_staging_alertmanager()
        self.assertEqual(first, "ok:recovered:streak=3")
        self.assertEqual(second, "ok")
        recovery.assert_called_once()

    def test_transient_blip_recovers_silently(self):
        """A streak that never crossed the threshold must recover without
        any recovery post — no on-call noise from a single blip."""
        with self._fail_probe():
            tasks.probe_staging_alertmanager()
            tasks.probe_staging_alertmanager()
        with self._succeed_probe(), patch.object(
            tasks, "_post_probe_recovery"
        ) as recovery:
            result = tasks.probe_staging_alertmanager()
        self.assertEqual(result, "ok")
        recovery.assert_not_called()

    def test_clean_success_does_not_post_recovery(self):
        """A success with no prior failure streak must stay a plain ok."""
        with self._succeed_probe(), patch.object(
            tasks, "_post_probe_recovery"
        ) as recovery:
            result = tasks.probe_staging_alertmanager()
        self.assertEqual(result, "ok")
        recovery.assert_not_called()

    @override_settings(STAGING_ALERTMANAGER_URL=None)
    def test_unconfigured_alertmanager_url_counts_as_probe_failure(self):
        """A missing STAGING_ALERTMANAGER_URL is treated as "dependency
        unavailable" (it IS unavailable from this worker's perspective)
        rather than a no-op success, so a misconfigured staging
        deployment surfaces in the drill channel after the same
        threshold as a real outage."""
        with patch.object(tasks, "_post_probe_failure") as post:
            for _ in range(3):
                last = tasks.probe_staging_alertmanager()
        self.assertEqual(last, "failed:posted:streak=3")
        post.assert_called_once()


@override_settings(
    STAGING_ALERTMANAGER_URL="https://am.staging.example.com",
    STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
    STAGING_ALERTMANAGER_PROBE_FAILURE_THRESHOLD=3,
    CACHES=_LOCMEM_CACHE,
)
class ProbeFailureMessageTests(SimpleTestCase):
    """The probe's message must be DISTINCT from the canary / routing-
    check messages — that distinction is the whole point of the probe.
    A future refactor that accidentally reused the canary message
    wording would silently re-introduce the "three indistinguishable
    drill posts per outage" problem this task exists to solve."""

    def setUp(self):
        cache.delete(tasks._PROBE_FAILURE_STREAK_CACHE_KEY)

    def tearDown(self):
        cache.delete(tasks._PROBE_FAILURE_STREAK_CACHE_KEY)

    def test_probe_message_is_distinct_from_canary_messages(self):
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
            "_probe_alertmanager_status",
            side_effect=urllib.error.URLError("dns failure"),
        ), patch.object(tasks.urllib.request, "urlopen", side_effect=fake_urlopen):
            for _ in range(3):
                tasks.probe_staging_alertmanager()

        body = captured["body"]
        # Distinct keyword, NOT "Audit alert canary FAILED" nor
        # "Page-canary ROUTING regression".
        self.assertIn("dependency UNAVAILABLE", body)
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
            "_probe_alertmanager_status",
            side_effect=urllib.error.URLError("dns failure"),
        ), patch.object(tasks.urllib.request, "urlopen", side_effect=fake_urlopen):
            for _ in range(3):
                tasks.probe_staging_alertmanager()
        with patch.object(
            tasks, "_probe_alertmanager_status", return_value=None
        ), patch.object(tasks.urllib.request, "urlopen", side_effect=fake_urlopen):
            tasks.probe_staging_alertmanager()

        body = captured["body"]
        # Distinct headline from BOTH the unavailable post and the canary
        # success. (The body may *reference* the earlier UNAVAILABLE post
        # to close the loop, but its headline keyword is RECOVERED.)
        self.assertIn("dependency RECOVERED", body)
        self.assertNotIn(":warning: Staging Alertmanager dependency UNAVAILABLE", body)
        self.assertNotIn("Audit alert canary FAILED", body)
        # Reports outage length derived from streak (3) × cadence (15m)
        # = ~45 minutes, so on-call can gauge how long it was down.
        self.assertIn("was down for ~45 minutes", body)


@override_settings(
    STAGING_ALERTMANAGER_URL="https://am.staging.example.com",
    STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
    STAGING_ALERTMANAGER_PROBE_FAILURE_THRESHOLD=3,
    CACHES=_LOCMEM_CACHE,
)
class ProbeWebhookOutageMetricTests(SimpleTestCase):
    """When the drill webhook is itself broken AT THE SAME TIME as
    Alertmanager, the probe's primary escalation channel is unavailable.
    The Prometheus counter is the fallback signal that scrape-based
    alerting can still surface — pin that wiring."""

    def setUp(self):
        cache.delete(tasks._PROBE_FAILURE_STREAK_CACHE_KEY)

    def tearDown(self):
        cache.delete(tasks._PROBE_FAILURE_STREAK_CACHE_KEY)

    def _counter_value(self):
        # ``_value.get()`` works for both single-process and multiproc
        # backends in tests where PROMETHEUS_MULTIPROC_DIR is unset.
        return staging_alertmanager_probe_webhook_failures_total._value.get()

    def test_webhook_post_failure_bumps_counter(self):
        before = self._counter_value()
        with patch.object(
            tasks,
            "_probe_alertmanager_status",
            side_effect=urllib.error.URLError("boom"),
        ), patch.object(
            tasks.urllib.request,
            "urlopen",
            side_effect=urllib.error.URLError("webhook down"),
        ):
            for _ in range(3):
                tasks.probe_staging_alertmanager()
        after = self._counter_value()
        self.assertEqual(after - before, 1)


class ProbeAlertmanagerStatusContractTests(SimpleTestCase):
    """The probe's success criterion must reject a half-up Alertmanager
    (responding but not serving config). Treating that as healthy would
    let a partial outage silently pass the probe while still breaking
    every canary that depends on Alertmanager — which is the exact
    indistinguishability this probe is supposed to remove."""

    @override_settings(STAGING_ALERTMANAGER_URL=None)
    def test_unset_url_raises(self):
        with self.assertRaises(RuntimeError):
            tasks._probe_alertmanager_status()

    @override_settings(STAGING_ALERTMANAGER_URL="https://am.staging.example.com")
    def test_response_without_config_block_raises(self):
        class _Resp:
            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *a):
                return False

            def read(self_inner):
                return b'{"uptime": "ok"}'  # no ``config`` key

        with patch.object(
            tasks.urllib.request, "urlopen", return_value=_Resp()
        ):
            with self.assertRaises(RuntimeError):
                tasks._probe_alertmanager_status()

    @override_settings(STAGING_ALERTMANAGER_URL="https://am.staging.example.com")
    def test_response_with_config_block_succeeds(self):
        class _Resp:
            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *a):
                return False

            def read(self_inner):
                return b'{"config": {"original": "route: {}"}}'

        with patch.object(
            tasks.urllib.request, "urlopen", return_value=_Resp()
        ):
            tasks._probe_alertmanager_status()  # must not raise

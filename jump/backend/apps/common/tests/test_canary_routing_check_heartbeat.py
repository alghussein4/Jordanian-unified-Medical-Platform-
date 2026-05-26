"""Tests for the routing-check liveness watchdog.

``check_canary_routing_check_heartbeat`` is the watchdog that alerts
when the two routing-check Beat entries themselves go silent. Without
it, a stopped Celery Beat / broken staging settings module / mid-task
exception would defeat the lead-time-before-canary design — the
routing check goes quiet and the canary's misreport becomes the only
signal again.

These tests pin the contract that matters operationally:

- A successful routing-check run records a per-action last-success
  timestamp.
- A failing routing-check run does NOT record a success (otherwise a
  consistently failing check would masquerade as live).
- The watchdog returns ``ok`` when both checks are within the window.
- The watchdog posts a distinct "heartbeat missed" message for each
  check that has gone stale, and the message names the action label
  so on-call knows which check went silent.
- Per-check posts are throttled (one per window) so a multi-day
  silence does not produce one drill-channel post per hour.
- A successful run of a routing check clears its throttle so a
  re-outage after recovery alerts promptly.
"""

from __future__ import annotations

import time
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from apps.common import tasks
from apps.common.metrics import routing_check_heartbeat_watchdog_runs_total


_BASE_SETTINGS = dict(
    STAGING_ALERTMANAGER_URL="https://am.staging.example.com",
    STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
    STAGING_CANARY_ROUTING_CHECK_MAX_AGE_SECONDS=26 * 60 * 60,
    # The watchdog tracks per-check last-success and per-check throttle
    # entries in the Django cache. In prod / staging that is Redis; in
    # tests we swap to local-memory so the suite doesn't depend on a
    # live Redis instance — same shape as test_staging_alertmanager_probe.
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "routing-check-heartbeat-tests",
        }
    },
)


def _clear_heartbeat_cache() -> None:
    for action, _label, _task in tasks._ROUTING_CHECKS_FOR_HEARTBEAT:
        cache.delete(tasks._routing_check_last_success_key(action))
        cache.delete(tasks._routing_check_heartbeat_throttle_key(action))


@override_settings(**_BASE_SETTINGS)
class RecordRoutingCheckSuccessTests(SimpleTestCase):
    def setUp(self):
        _clear_heartbeat_cache()

    def tearDown(self):
        _clear_heartbeat_cache()

    def test_record_stamps_timestamp_and_clears_throttle(self):
        action = "canary.warning"
        # Pre-seed a throttle entry as if a prior staleness alert had
        # been posted; the success should clear it so a future
        # staleness alerts promptly.
        cache.set(tasks._routing_check_heartbeat_throttle_key(action), 1, 60)
        before = int(time.time())
        tasks._record_routing_check_success(action)
        stamped = cache.get(tasks._routing_check_last_success_key(action))
        self.assertIsNotNone(stamped)
        self.assertGreaterEqual(int(stamped), before)
        self.assertIsNone(
            cache.get(tasks._routing_check_heartbeat_throttle_key(action))
        )


@override_settings(**_BASE_SETTINGS)
class HeartbeatWatchdogTests(SimpleTestCase):
    def setUp(self):
        _clear_heartbeat_cache()

    def tearDown(self):
        _clear_heartbeat_cache()

    def _stamp(self, action: str, ts: int) -> None:
        cache.set(
            tasks._routing_check_last_success_key(action),
            ts,
            tasks._ROUTING_CHECK_LAST_SUCCESS_TTL_SECONDS,
        )

    def test_both_checks_fresh_returns_ok_and_does_not_post(self):
        now = int(time.time())
        self._stamp("canary.warning", now - 60)
        self._stamp("canary.page", now - 60)
        with patch.object(
            tasks, "_post_routing_check_heartbeat_failure"
        ) as post:
            result = tasks.check_canary_routing_check_heartbeat()
        self.assertEqual(result, "ok")
        post.assert_not_called()

    def test_never_recorded_check_posts_with_action_label(self):
        # No stamps for either action — both stale, both must post,
        # and the action label must be carried into the message kwargs
        # so on-call can tell which check went silent.
        with patch.object(
            tasks, "_post_routing_check_heartbeat_failure"
        ) as post:
            result = tasks.check_canary_routing_check_heartbeat()
        self.assertTrue(result.startswith("stale:"))
        self.assertIn("posted=", result)
        actions_posted = {call.kwargs["action"] for call in post.call_args_list}
        self.assertEqual(actions_posted, {"canary.warning", "canary.page"})
        # last_success=None branch — the message helper must receive
        # None rather than a fabricated old timestamp, so it can render
        # the "never (no successful run recorded)" wording.
        for call in post.call_args_list:
            self.assertIsNone(call.kwargs["last_success"])

    def test_stale_check_posts_and_fresh_check_does_not(self):
        now = int(time.time())
        # Warning fresh, page stale (40h old, > 26h window).
        self._stamp("canary.warning", now - 60)
        self._stamp("canary.page", now - 40 * 60 * 60)
        with patch.object(
            tasks, "_post_routing_check_heartbeat_failure"
        ) as post:
            result = tasks.check_canary_routing_check_heartbeat()
        self.assertIn("posted=canary.page", result)
        self.assertNotIn("canary.warning", result)
        post.assert_called_once()
        self.assertEqual(post.call_args.kwargs["action"], "canary.page")

    def test_second_run_within_window_is_throttled(self):
        # Both never-recorded → first run posts twice, second run
        # throttles both (no per-hour drill spam during a sustained
        # outage).
        with patch.object(
            tasks, "_post_routing_check_heartbeat_failure"
        ) as post:
            first = tasks.check_canary_routing_check_heartbeat()
            second = tasks.check_canary_routing_check_heartbeat()
        self.assertEqual(post.call_count, 2)  # one per check, once
        self.assertIn("posted=", first)
        self.assertIn("throttled=", second)
        self.assertNotIn("posted=", second)

    def test_success_clears_throttle_so_reoutage_alerts_promptly(self):
        # Stale → post → throttled. Then routing check recovers
        # (records success) → goes stale again → must post immediately
        # rather than be suppressed by the leftover throttle entry.
        with patch.object(
            tasks, "_post_routing_check_heartbeat_failure"
        ) as post:
            tasks.check_canary_routing_check_heartbeat()  # posts both
            self.assertEqual(post.call_count, 2)
            tasks._record_routing_check_success("canary.warning")
            # Now warning is fresh; page still stale (and throttled).
            # Manually re-stale warning to simulate a re-outage.
            cache.delete(
                tasks._routing_check_last_success_key("canary.warning")
            )
            post.reset_mock()
            result = tasks.check_canary_routing_check_heartbeat()
        # Warning re-outaged and its throttle was cleared by the
        # interim success → must post. Page still throttled → no post.
        actions_posted = {call.kwargs["action"] for call in post.call_args_list}
        self.assertEqual(actions_posted, {"canary.warning"})
        self.assertIn("posted=canary.warning", result)
        self.assertIn("throttled=canary.page", result)


@override_settings(**_BASE_SETTINGS)
class WatchdogOwnLivenessSignalTests(SimpleTestCase):
    """The watchdog itself is just another Beat entry — if Beat stops
    or the task raises before reaching its drill-channel post, the
    watchdog goes silent and the routing checks become unmonitored
    again with no signal at all. The external signal that proves the
    watchdog is alive is ``routing_check_heartbeat_watchdog_runs_total``,
    which Prometheus scrapes and an ``absent()``-style alert
    (``RoutingCheckHeartbeatWatchdogAbsent``) pages on.

    Pin two behaviours here:
      - Every invocation increments the counter (so a healthy run is
        observably alive to the scrape-based alerting stack).
      - The increment happens BEFORE any cache lookup, so a broken
        cache (the most likely cause of a mid-task exception) still
        leaves a check-in trail. Without that ordering, the very
        failure mode the absent() alert is supposed to catch would
        silence both the drill-channel post AND the liveness signal.
    """

    def setUp(self):
        _clear_heartbeat_cache()

    def tearDown(self):
        _clear_heartbeat_cache()

    @staticmethod
    def _counter_value() -> float:
        # The counter has no labels, so a single sample carries the
        # full value. We read directly off the collector rather than
        # going through the /api/v1/metrics view so the test stays
        # focused on the watchdog contract rather than the exposition
        # endpoint's auth model.
        for metric in routing_check_heartbeat_watchdog_runs_total.collect():
            for sample in metric.samples:
                if sample.name.endswith("_total"):
                    return sample.value
        return 0.0

    def test_each_invocation_increments_the_liveness_counter(self):
        before = self._counter_value()
        tasks.check_canary_routing_check_heartbeat()
        tasks.check_canary_routing_check_heartbeat()
        self.assertEqual(self._counter_value() - before, 2.0)

    def test_counter_increments_even_when_cache_lookup_raises(self):
        # Simulate the "task raises before reaching its drill-channel
        # post" failure mode by making the first cache.get blow up.
        # The watchdog's drill-channel post is gated on the rest of
        # the body running, so under this failure mode the ONLY
        # remaining signal that the watchdog is alive is the
        # Prometheus counter — which must therefore have been
        # incremented before the cache lookup.
        before = self._counter_value()
        with patch.object(
            tasks.cache, "get", side_effect=RuntimeError("redis down")
        ):
            with self.assertRaises(RuntimeError):
                tasks.check_canary_routing_check_heartbeat()
        self.assertEqual(self._counter_value() - before, 1.0)


@override_settings(**_BASE_SETTINGS)
class HeartbeatMessageTests(SimpleTestCase):
    """The heartbeat message must be DISTINCT from the routing-failure,
    canary, and Alertmanager-probe messages — that distinction is the
    whole point of the watchdog."""

    def setUp(self):
        _clear_heartbeat_cache()

    def tearDown(self):
        _clear_heartbeat_cache()

    def test_message_is_distinct_and_names_the_action(self):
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
            tasks.urllib.request, "urlopen", side_effect=fake_urlopen
        ):
            tasks._post_routing_check_heartbeat_failure(
                action="canary.warning",
                label="warning",
                task_name="apps.common.tasks.check_audit_warning_canary_routing",
                last_success=None,
                age_seconds=None,
                max_age_seconds=26 * 60 * 60,
            )
        body = captured["body"]
        # Distinct keyword.
        self.assertIn("HEARTBEAT MISSED", body)
        # Names the action label and the task so on-call knows which
        # check went silent.
        self.assertIn("canary.warning", body)
        self.assertIn("check_audit_warning_canary_routing", body)
        # NOT the other failure-mode wordings.
        self.assertNotIn("ROUTING regression", body)
        self.assertNotIn("dependency UNAVAILABLE", body)
        self.assertNotIn("Audit alert canary FAILED", body)


@override_settings(**_BASE_SETTINGS)
class RoutingCheckSuccessIntegrationTests(SimpleTestCase):
    """A successful routing-check run must stamp its action's last-
    success entry; a failing run must NOT. Otherwise a consistently
    failing check would still look live to the watchdog."""

    def setUp(self):
        _clear_heartbeat_cache()

    def tearDown(self):
        _clear_heartbeat_cache()

    def test_ok_path_records_success(self):
        from apps.common.alertmanager_routing import (
            Dispatch,
            WARNING_CANARY_ALERT_LABELS,
        )

        with patch.object(
            tasks, "_expected_drill_receiver", return_value="drill"
        ), patch.object(
            tasks, "_fetch_alertmanager_config_yaml", return_value="route: {}"
        ), patch.object(
            tasks, "load_config_with_lines", return_value={"route": {}}
        ), patch.object(
            tasks,
            "check_canary_routing",
            return_value=(True, [Dispatch(receiver="drill", path=())], ""),
        ):
            result = tasks._run_canary_routing_check(
                spec=tasks._WARNING_CANARY,
                labels=WARNING_CANARY_ALERT_LABELS,
                deadline_note="x",
                misconfigured_detail="y",
            )
        self.assertEqual(result, "ok")
        self.assertIsNotNone(
            cache.get(tasks._routing_check_last_success_key("canary.warning"))
        )

    def test_wrong_receiver_failure_does_not_record_success(self):
        from apps.common.alertmanager_routing import (
            Dispatch,
            WARNING_CANARY_ALERT_LABELS,
        )

        with patch.object(
            tasks, "_expected_drill_receiver", return_value="drill"
        ), patch.object(
            tasks, "_fetch_alertmanager_config_yaml", return_value="route: {}"
        ), patch.object(
            tasks, "load_config_with_lines", return_value={"route": {}}
        ), patch.object(
            tasks,
            "check_canary_routing",
            return_value=(False, [Dispatch(receiver="pager", path=[])], "wrong"),
        ), patch.object(
            tasks, "_post_canary_routing_failure"
        ):
            result = tasks._run_canary_routing_check(
                spec=tasks._WARNING_CANARY,
                labels=WARNING_CANARY_ALERT_LABELS,
                deadline_note="x",
                misconfigured_detail="y",
            )
        self.assertNotEqual(result, "ok")
        self.assertIsNone(
            cache.get(tasks._routing_check_last_success_key("canary.warning"))
        )

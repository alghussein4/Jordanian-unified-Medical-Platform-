"""Unit tests for ``apps.common.tasks.run_audit_alert_canary``.

The canary itself runs only nightly in staging and only surfaces via a
webhook, so a regression in its assertion logic (wrong label check,
swallowed exception in the failure-report path, accidentally treating
"Alertmanager unreachable" as success) would be invisible until either
a real threshold drift slipped past or a canary failure failed to page
the drill channel. These tests cover each of those failure modes so
the canary stays trustworthy between runs.

All HTTP I/O (to Alertmanager and the drill webhook), ``time.sleep``,
``time.monotonic``, ``threading.Thread`` and ``call_command`` are
mocked so the suite runs in milliseconds regardless of the real
15-minute / 10-minute deadlines in the SUT.
"""

from __future__ import annotations

import json
import re
import urllib.error
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings

import yaml

from apps.common import tasks
from apps.common.tasks import run_audit_alert_canary


ALERTMANAGER_URL = "https://alertmanager.staging.example.test"
WEBHOOK_URL = "https://chat.staging.example.test/hook/abc"

# Pulls every ``service=`` / ``job=`` label matcher out of a Prometheus
# rule expression, capturing the operator (``=`` or ``=~``) and the
# quoted value. Used by the scrape-target coverage conformance test to
# enumerate which scrape targets a rule filters on, so it can prove the
# canary's single-job pre-check actually covers all of them.
_RULE_SERVICE_JOB_MATCHER_RE = re.compile(
    r'\b(?:service|job)\s*(=~?)\s*"([^"]*)"'
)


def _rule_scrape_targets(expr: str) -> set[str]:
    """Return every concrete scrape target a rule expression filters on.

    Exact matchers (``service="jump-backend"``) contribute their literal
    value; regex matchers (``service=~"jump-backend|jump-worker"``)
    contribute each ``|``-separated alternative. Only plain alternations
    of literals are understood — which is all this repo's rules use — so
    a more exotic regex (character classes, anchors) surfaces here as the
    raw alternatives and still forces a conscious update rather than
    silently dropping a target.
    """
    targets: set[str] = set()
    for op, raw in _RULE_SERVICE_JOB_MATCHER_RE.findall(expr):
        if op == "=~":
            targets.update(part.strip() for part in raw.split("|") if part.strip())
        else:
            targets.add(raw.strip())
    return targets


def _canary_alert(
    *,
    severity: str = tasks.CANARY_SEVERITY,
    action: str = tasks.CANARY_ACTION,
    entity_type: str = tasks.CANARY_ENTITY_TYPE,
    alertname: str = tasks.CANARY_ALERT_NAME,
) -> dict:
    return {
        "labels": {
            "alertname": alertname,
            "action": action,
            "entity_type": entity_type,
            "severity": severity,
        },
    }


class _FakeResponse:
    """Minimal stand-in for the object returned by ``urllib.request.urlopen``.

    Supports both the ``with ... as resp:`` context-manager use the SUT
    relies on and the ``.read()`` call inside it.
    """

    def __init__(self, body: bytes = b"") -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *_exc) -> bool:
        return False


class _InlineThread:
    """Drop-in replacement for ``threading.Thread`` that runs ``target``
    synchronously on ``start()``.

    The canary spawns a background emitter so polling can overlap with
    emission; for tests, running it inline removes the only source of
    real concurrency and makes the assertions deterministic without
    needing thread-join timing tricks.
    """

    def __init__(self, target=None, name=None, daemon=None) -> None:
        self._target = target

    def start(self) -> None:
        if self._target is not None:
            self._target()

    def join(self, timeout=None) -> None:  # noqa: D401 - mimic API
        return None


class _FakeClock:
    """Monotonically increasing fake clock; each call advances by ``step``.

    Step is small enough that the SUT's 15-minute / 10-minute deadlines
    are reached in tens of iterations (each iteration is a single
    mocked ``urlopen`` call), so failure-path tests finish in
    milliseconds without sleeping.
    """

    def __init__(self, step: float = 10.0) -> None:
        self._t = 0.0
        self._step = step

    def monotonic(self) -> float:
        self._t += self._step
        return self._t


def _prom_up_payload(value: str = "1", job: str = "jump-backend") -> dict:
    """Shape-accurate Prometheus /api/v1/query response for ``up{job=...}``."""
    return _prom_up_multi({job: value})


def _prom_up_multi(job_values: dict) -> dict:
    """Prometheus /api/v1/query response carrying one `up` series per job.

    ``job_values`` maps each job name to its ``up`` value ("1"/"0"). A
    job omitted from the mapping contributes no series at all, which is
    how the "scrape target never discovered" case is simulated for a
    multi-job selector.
    """
    return {
        "status": "success",
        "data": {
            "resultType": "vector",
            "result": [
                {
                    "metric": {"__name__": "up", "job": job, "instance": "x:9100"},
                    "value": [1716_000_000.0, value],
                }
                for job, value in job_values.items()
            ],
        },
    }


def _build_urlopen(
    alert_sequence,
    webhook_calls,
    *,
    webhook_error=None,
    prom_sequence=None,
):
    """Return a fake ``urlopen`` covering Alertmanager, Prometheus + webhook calls.

    Alertmanager GETs are routed by URL substring; each call consumes
    the next entry from ``alert_sequence`` (an entry is either a list
    of alert dicts or an ``Exception`` to raise). Once the sequence is
    exhausted the LAST entry is reused, so polling loops have a stable
    terminal state without having to size the sequence to the deadline.

    Prometheus ``/api/v1/query`` GETs are routed similarly via
    ``prom_sequence`` (each entry is either a payload dict or an
    Exception). If ``prom_sequence`` is None, the canary's scrape-target
    pre-check is assumed to be skipped (``STAGING_PROMETHEUS_URL`` unset);
    if a Prometheus call still arrives the test fails loudly.

    Webhook POSTs are appended to ``webhook_calls`` as decoded JSON so
    tests can assert on the message body that would have been sent.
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
        # Anything else is the drill-channel webhook POST.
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
)
class RunAuditAlertCanaryTests(SimpleTestCase):
    """Behaviour of ``run_audit_alert_canary`` under each documented outcome."""

    def setUp(self) -> None:
        clock = _FakeClock(step=10.0)
        patches = [
            patch("apps.common.tasks.time.sleep", lambda *_a, **_k: None),
            patch("apps.common.tasks.time.monotonic", clock.monotonic),
            patch("apps.common.tasks.threading.Thread", _InlineThread),
            patch("apps.common.tasks.call_command", MagicMock(return_value=None)),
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

    # (a) Happy path.
    def test_happy_path_returns_ok_without_posting_to_drill_channel(self) -> None:
        # First Alertmanager poll: canary alert is active with the
        # expected labels (appear phase succeeds). Second poll: alert
        # has cleared (resolve phase succeeds).
        self._install_urlopen([[_canary_alert()], []])

        result = run_audit_alert_canary()

        self.assertEqual(result, "ok")
        self.assertEqual(
            self.webhook_calls, [],
            "Happy path must not page the drill channel.",
        )

    # (b) Alert never appears.
    def test_alert_never_appears_posts_failure_with_assertion_message(self) -> None:
        self._install_urlopen([[]])  # Alertmanager always reports nothing active.

        result = run_audit_alert_canary()

        self.assertEqual(result, "failed:not_fired")
        self.assertEqual(len(self.webhook_calls), 1)
        msg = self.webhook_calls[0]["body"]["text"]
        self.assertIn(tasks.CANARY_ALERT_NAME, msg)
        self.assertIn("did not appear", msg)
        self.assertIn(ALERTMANAGER_URL, msg, "Failure message links to staging AM.")

    # (c) Alert appears with wrong labels.
    def test_alert_with_wrong_severity_label_posts_failure(self) -> None:
        # alertname/action/entity_type match (so the canary recognises it
        # as "its" alert) but severity is wrong — the exact regression
        # the label assertion exists to catch.
        self._install_urlopen([[_canary_alert(severity="critical")]])

        result = run_audit_alert_canary()

        self.assertEqual(result, "failed:bad_labels")
        self.assertEqual(len(self.webhook_calls), 1)
        msg = self.webhook_calls[0]["body"]["text"]
        self.assertIn("severity=", msg)
        self.assertIn("'critical'", msg)
        self.assertIn("expected 'warning'", msg)

    # (d) Alert appears but never resolves.
    def test_alert_never_resolves_posts_failure(self) -> None:
        # Appear poll matches; every subsequent resolve poll keeps
        # finding the same alert active, so the resolve deadline
        # eventually expires.
        self._install_urlopen([[_canary_alert()]])

        result = run_audit_alert_canary()

        self.assertEqual(result, "failed:not_resolved")
        self.assertEqual(len(self.webhook_calls), 1)
        msg = self.webhook_calls[0]["body"]["text"]
        self.assertIn("did not", msg)
        self.assertIn("resolve", msg)
        self.assertIn(tasks.CANARY_ALERT_NAME, msg)

    # (e) Alertmanager unreachable while polling.
    def test_alertmanager_unreachable_is_treated_as_failure(self) -> None:
        # Every poll raises a network error. Crucially this must NOT be
        # treated as "alert resolved / nothing to see" — the canary
        # cannot prove the alert fired, so it must page.
        self._install_urlopen([urllib.error.URLError("connection refused")])

        result = run_audit_alert_canary()

        self.assertEqual(result, "failed:not_fired")
        self.assertEqual(len(self.webhook_calls), 1)
        msg = self.webhook_calls[0]["body"]["text"]
        self.assertIn("did not appear", msg)

    # (e′) Alertmanager URL missing entirely — fail-fast branch.
    @override_settings(STAGING_ALERTMANAGER_URL=None)
    def test_alertmanager_url_unset_fails_fast_and_pages(self) -> None:
        # Capture the webhook POST even though no Alertmanager call
        # should ever happen on this branch.
        self._install_urlopen([[]])

        result = run_audit_alert_canary()

        self.assertEqual(result, "failed:misconfigured")
        self.assertEqual(len(self.webhook_calls), 1)
        msg = self.webhook_calls[0]["body"]["text"]
        self.assertIn("STAGING_ALERTMANAGER_URL", msg)

    # (f′) Drill webhook configured but POST fails — secondary
    # escalation must still surface the failure. Without this, a broken
    # webhook (DNS, 5xx, wrong URL) would reduce a real canary failure
    # to a log line that nobody is guaranteed to read, defeating the
    # canary's whole point. The scrape-based alerting stack already
    # collects audit_canary_webhook_failures_total, so asserting the
    # counter increments here pins down the second escalation path.
    def test_drill_webhook_post_failure_increments_prometheus_counter(self) -> None:
        from apps.common import metrics

        counter = metrics.audit_canary_webhook_failures_total.labels(
            alert_name=tasks.CANARY_ALERT_NAME,
            severity=tasks.CANARY_SEVERITY,
        )
        before = counter._value.get()

        # Alertmanager poll returns no canary → canary will try to
        # POST a failure to the webhook. Webhook POST raises a network
        # error to simulate a broken webhook.
        self._install_urlopen(
            [[]],
            webhook_error=urllib.error.URLError("connection refused"),
        )

        with self.assertLogs("apps.common.tasks", level="ERROR") as cm:
            result = run_audit_alert_canary()

        self.assertEqual(result, "failed:not_fired")
        # The webhook call WAS attempted (so the body landed in
        # webhook_calls) even though urlopen raised — the secondary
        # path must engage from the exception handler, not from the
        # webhook-unset branch.
        self.assertEqual(len(self.webhook_calls), 1)
        after = counter._value.get()
        self.assertEqual(
            after - before, 1.0,
            "Webhook POST failure must increment "
            "audit_canary_webhook_failures_total so the scrape-based "
            "alerting stack still surfaces the canary failure.",
        )
        joined = "\n".join(cm.output)
        self.assertIn("Failed to post audit canary failure", joined)

    # (g) Prometheus scrape target is down BEFORE emission starts.
    @override_settings(STAGING_PROMETHEUS_URL="https://prom.staging.example.test")
    def test_scrape_target_down_pre_emission_fails_fast_and_names_target(self) -> None:
        # Prometheus reports up{job="jump-backend"}=0 → the rate window
        # will stay flat regardless of how aggressively we emit, so the
        # canary must fail fast with a target-named message instead of
        # burning the full 15-minute appear deadline pointing ops at
        # Alertmanager.
        from apps.common import tasks

        call_command = tasks.call_command  # captured for assertion below
        self._install_urlopen([[]], prom_sequence=[_prom_up_payload(value="0")])

        with patch(
            "apps.common.tasks.call_command", wraps=call_command
        ) as call_mock:
            result = run_audit_alert_canary()

        self.assertEqual(result, "failed:scrape_target_down")
        # Emission must NOT have run: pre-check fails fast.
        self.assertEqual(
            call_mock.call_count, 0,
            "force_audit_failure should not be invoked when the scrape "
            "target is already down — emission would be pointless and "
            "would still drop audit rows.",
        )
        self.assertEqual(len(self.webhook_calls), 1)
        msg = self.webhook_calls[0]["body"]["text"]
        self.assertIn('job="jump-backend"', msg)
        self.assertIn("scrape target", msg.lower())

    # (g′) Prometheus itself unreachable: still a fail-fast failure with
    # the scrape-target message, not the generic Alertmanager timeout.
    @override_settings(STAGING_PROMETHEUS_URL="https://prom.staging.example.test")
    def test_prometheus_unreachable_fails_fast_with_scrape_target_message(self) -> None:
        self._install_urlopen(
            [[]],
            prom_sequence=[urllib.error.URLError("connection refused")],
        )

        result = run_audit_alert_canary()

        self.assertEqual(result, "failed:scrape_target_down")
        self.assertEqual(len(self.webhook_calls), 1)
        msg = self.webhook_calls[0]["body"]["text"]
        self.assertIn('job="jump-backend"', msg)
        self.assertIn("Prometheus", msg)

    # (g″) Prometheus has no `up` samples for the configured job: the
    # scrape config almost certainly has the wrong job name, and again
    # the canary cannot prove anything by emitting — fail fast.
    @override_settings(STAGING_PROMETHEUS_URL="https://prom.staging.example.test")
    def test_scrape_target_unknown_job_fails_fast(self) -> None:
        empty_prom = {
            "status": "success",
            "data": {"resultType": "vector", "result": []},
        }
        self._install_urlopen([[]], prom_sequence=[empty_prom])

        result = run_audit_alert_canary()

        self.assertEqual(result, "failed:scrape_target_down")
        self.assertEqual(len(self.webhook_calls), 1)
        msg = self.webhook_calls[0]["body"]["text"]
        self.assertIn('job="jump-backend"', msg)

    # (g‴) Scrape target healthy pre-emission but goes DOWN during the
    # appear poll. The early-abort path in _poll_until must catch this
    # without waiting out the full appear deadline, and the resulting
    # failure must carry the scrape-target message rather than the
    # generic "did not appear" timeout.
    @override_settings(STAGING_PROMETHEUS_URL="https://prom.staging.example.test")
    def test_scrape_target_failing_mid_poll_aborts_with_scrape_message(self) -> None:
        # Pre-check: up=1 (healthy). Subsequent in-poll checks: up=0
        # (target went down). Alertmanager always reports no canary
        # alert active, so without the abort path this would otherwise
        # report "did not appear".
        self._install_urlopen(
            [[]],
            prom_sequence=[
                _prom_up_payload(value="1"),
                _prom_up_payload(value="0"),
            ],
        )

        result = run_audit_alert_canary()

        self.assertEqual(result, "failed:scrape_target_down")
        self.assertEqual(len(self.webhook_calls), 1)
        msg = self.webhook_calls[0]["body"]["text"]
        self.assertIn('job="jump-backend"', msg)
        self.assertIn("scrape target", msg.lower())

    # (g⁗) Prometheus URL is set and scrape target is healthy through
    # the whole run → behaviour is unchanged (happy path still works).
    @override_settings(STAGING_PROMETHEUS_URL="https://prom.staging.example.test")
    def test_scrape_target_healthy_preserves_happy_path(self) -> None:
        self._install_urlopen(
            [[_canary_alert()], []],
            prom_sequence=[_prom_up_payload(value="1")],
        )

        result = run_audit_alert_canary()

        self.assertEqual(result, "ok")
        self.assertEqual(self.webhook_calls, [])

    # (h) Multi-service rule: the canary is configured to watch two
    # scrape jobs (e.g. a rule refactored to
    # service=~"jump-backend|jump-worker"). One target is up, the other
    # down → the canary must fail fast and name the SPECIFIC down target,
    # not just pass because one of the two happened to be healthy.
    @override_settings(
        STAGING_PROMETHEUS_URL="https://prom.staging.example.test",
        STAGING_PROMETHEUS_SCRAPE_JOBS=["jump-backend", "jump-worker"],
    )
    def test_multi_job_one_target_down_fails_and_names_it(self) -> None:
        self._install_urlopen(
            [[]],
            prom_sequence=[
                _prom_up_multi({"jump-backend": "1", "jump-worker": "0"}),
            ],
        )

        result = run_audit_alert_canary()

        self.assertEqual(result, "failed:scrape_target_down")
        self.assertEqual(len(self.webhook_calls), 1)
        msg = self.webhook_calls[0]["body"]["text"]
        # The specific dead target is named; the healthy one is not the
        # subject of the failure.
        self.assertIn('job="jump-worker"', msg)
        self.assertIn("scrape target", msg.lower())

    # (h′) Multi-service rule: one of the two configured jobs has no
    # `up` samples at all (scrape config never loaded it / wrong job
    # name). The canary must fail fast naming the missing target rather
    # than passing because the other job is healthy.
    @override_settings(
        STAGING_PROMETHEUS_URL="https://prom.staging.example.test",
        STAGING_PROMETHEUS_SCRAPE_JOBS=["jump-backend", "jump-worker"],
    )
    def test_multi_job_missing_target_fails_and_names_it(self) -> None:
        self._install_urlopen(
            [[]],
            prom_sequence=[_prom_up_multi({"jump-backend": "1"})],
        )

        result = run_audit_alert_canary()

        self.assertEqual(result, "failed:scrape_target_down")
        self.assertEqual(len(self.webhook_calls), 1)
        msg = self.webhook_calls[0]["body"]["text"]
        self.assertIn('job="jump-worker"', msg)

    # (h″) Multi-service rule: every configured target healthy → the
    # happy path is preserved end-to-end.
    @override_settings(
        STAGING_PROMETHEUS_URL="https://prom.staging.example.test",
        STAGING_PROMETHEUS_SCRAPE_JOBS=["jump-backend", "jump-worker"],
    )
    def test_multi_job_all_targets_healthy_preserves_happy_path(self) -> None:
        self._install_urlopen(
            [[_canary_alert()], []],
            prom_sequence=[
                _prom_up_multi({"jump-backend": "1", "jump-worker": "1"}),
            ],
        )

        result = run_audit_alert_canary()

        self.assertEqual(result, "ok")
        self.assertEqual(self.webhook_calls, [])

    # (f) Drill webhook unset — the failure must still leave a trail.
    @override_settings(STAGING_DRILL_WEBHOOK_URL=None)
    def test_drill_webhook_unset_logs_failure_without_crashing(self) -> None:
        self._install_urlopen([[]])

        with self.assertLogs("apps.common.tasks", level="ERROR") as cm:
            result = run_audit_alert_canary()

        self.assertEqual(result, "failed:not_fired")
        self.assertEqual(
            self.webhook_calls, [],
            "No webhook configured → no POST should happen.",
        )
        joined = "\n".join(cm.output)
        # Both the assertion itself and the "webhook unset" notice must
        # land in the logs so the failure isn't completely silent.
        self.assertIn("did not appear", joined)
        self.assertIn("STAGING_DRILL_WEBHOOK_URL is unset", joined)


class RuleConformanceTests(SimpleTestCase):
    """Fail loudly if the Prometheus rule file and the canary disagree.

    The canary's whole job is to prove the alert rule still fires the
    way ops expects. If someone retunes the rule (renames the alert,
    bumps ``for:``, swaps the rate window, drops the severity label)
    without updating ``apps.common.tasks``, the canary would either
    start failing for a cosmetic reason or — much worse — start
    silently passing because it now polls for an alert that no longer
    exists under that name. These tests cover that exact drift by
    re-reading the rule file independently of the SUT and comparing
    against the spec the canary mirrors.
    """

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

    def _assert_spec_matches_rule(self, spec: tasks._CanarySpec) -> None:
        self.assertIn(
            spec.alert_name, self.rules_by_name,
            f"Canary asserts on alert {spec.alert_name!r}, which is not in "
            f"{tasks.RULE_FILE_PATH}. Did the rule get renamed?",
        )
        rule = self.rules_by_name[spec.alert_name]
        rule_labels = rule.get("labels") or {}
        self.assertEqual(
            rule_labels.get("severity"), spec.severity,
            f"Severity label drift for {spec.alert_name}: rule file says "
            f"{rule_labels.get('severity')!r}, canary expects "
            f"{spec.severity!r}.",
        )
        self.assertEqual(
            tasks._parse_prom_duration(rule["for"]), spec.for_seconds,
            f"`for:` drift for {spec.alert_name}: rule file says "
            f"{rule['for']!r}, canary mirrors {spec.for_seconds}s.",
        )
        rate_match = tasks._RATE_WINDOW_RE.search(rule["expr"])
        self.assertIsNotNone(
            rate_match,
            f"Rule {spec.alert_name} no longer has a parseable "
            f"rate(...[window]) expression; canary cannot mirror it.",
        )
        self.assertEqual(
            tasks._parse_prom_duration(rate_match.group(1)),
            spec.rate_window_seconds,
            f"Rate-window drift for {spec.alert_name}: rule file uses "
            f"[{rate_match.group(1)}], canary mirrors "
            f"{spec.rate_window_seconds}s.",
        )

    def test_warning_canary_matches_rule_file(self) -> None:
        self._assert_spec_matches_rule(tasks._WARNING_CANARY)

    def test_page_canary_matches_rule_file(self) -> None:
        self._assert_spec_matches_rule(tasks._PAGE_CANARY)

    def test_canary_covers_every_audit_rule(self) -> None:
        # If a new alert is added to the rule file, someone needs to
        # decide whether the canary should cover it too — fail here so
        # that decision is conscious rather than accidental.
        #
        # The audit canary's job is to prove the *audit-emission*
        # alerts still fire end-to-end (emit → scrape → rule → route),
        # so it only covers rules whose expression references
        # ``audit_record_failures_total``. Watchdog-style liveness
        # alerts (e.g. ``RoutingCheckHeartbeatWatchdogAbsent``, which
        # alerts on an ``absent()`` of a counter the watchdog itself
        # increments) are *external* signals about the alerting
        # plumbing rather than rules a synthetic audit emission could
        # exercise — they belong to a different test surface (the
        # watchdog's own tests in
        # ``test_canary_routing_check_heartbeat.py``) and would be a
        # false positive for this coverage check. Filter to the
        # emission rules so adding a future audit-emission rule still
        # forces a conscious canary-spec decision.
        emission_rules = {
            name
            for name, rule in self.rules_by_name.items()
            if "audit_record_failures_total" in (rule.get("expr") or "")
        }
        covered = {
            tasks._WARNING_CANARY.alert_name,
            tasks._PAGE_CANARY.alert_name,
        }
        self.assertEqual(
            emission_rules, covered,
            f"Audit-emission rules {emission_rules} do not match the "
            f"alerts the canary covers {covered}. Add a canary spec (or "
            f"update this test) for the new rule.",
        )

    def test_canary_scrape_check_covers_every_rule_service_target(self) -> None:
        # The canary's scrape-target pre-check
        # (apps.common.tasks._check_scrape_target_health) queries only
        # ``up{job="<_prometheus_scrape_job()>"}`` — a single job that
        # mirrors the ``service="jump-backend"`` label in today's rules.
        # If a covered rule is later refactored to span more services
        # (e.g. ``service=~"jump-backend|jump-worker"``), the canary
        # would verify only one of those scrape targets and could
        # silently pass while the other is dead — exactly the blind spot
        # this guard exists for. Fail loudly, naming both files, when the
        # rule references a service the canary isn't checking.
        covered = set(tasks._prometheus_scrape_jobs())
        for spec in (tasks._WARNING_CANARY, tasks._PAGE_CANARY):
            with self.subTest(alert=spec.alert_name):
                rule = self.rules_by_name[spec.alert_name]
                referenced = _rule_scrape_targets(rule["expr"])
                self.assertTrue(
                    referenced,
                    f"Rule {spec.alert_name} in {tasks.RULE_FILE_PATH} has "
                    f"no parseable service=/job= label matcher, but the "
                    f"canary's scrape-target pre-check in apps.common.tasks "
                    f"assumes one (it queries up{{job=...}}). Either the "
                    f"rule lost its service filter or the matcher syntax "
                    f"changed; update the canary accordingly.",
                )
                missing = referenced - covered
                self.assertEqual(
                    missing, set(),
                    f"Rule {spec.alert_name} in {tasks.RULE_FILE_PATH} "
                    f"filters on scrape target(s) {sorted(referenced)}, but "
                    f"the canary's scrape-target pre-check in "
                    f"apps.common.tasks (_check_scrape_target_health via "
                    f"_prometheus_scrape_job) only covers {sorted(covered)}. "
                    f"It would verify {sorted(covered & referenced)} and "
                    f"silently ignore {sorted(missing)} — a dead scrape "
                    f"target there would let the canary pass while the "
                    f"audit metric never rises. Extend the canary to check "
                    f"every job the rule covers.",
                )

    def test_threshold_matches_rule_file(self) -> None:
        # Threshold drift is the silent regression this guard exists
        # for: a rule bumped from ``> 0.1`` to ``> 1.0`` without
        # touching the canary would still parse, still load, and still
        # fire emissions — but the rate would no longer clear the
        # threshold and the canary would report "did not appear" every
        # night with no hint that the cause was a rule retune.
        for spec in (tasks._WARNING_CANARY, tasks._PAGE_CANARY):
            with self.subTest(alert=spec.alert_name):
                rule = self.rules_by_name[spec.alert_name]
                m = tasks._THRESHOLD_RE.search(rule["expr"])
                self.assertIsNotNone(
                    m,
                    f"Rule {spec.alert_name} no longer has a trailing "
                    f"`> <number>` threshold in {tasks.RULE_FILE_PATH}; "
                    f"canary cannot mirror it.",
                )
                self.assertEqual(
                    float(m.group(1)), spec.threshold,
                    f"Threshold drift for {spec.alert_name}: rule file "
                    f"({tasks.RULE_FILE_PATH}) says `> {m.group(1)}`, "
                    f"canary spec in apps.common.tasks mirrors "
                    f"{spec.threshold}.",
                )

    def test_emission_rate_exceeds_rule_threshold(self) -> None:
        # The Prometheus rule fires only when
        # ``rate(audit_record_failures_total[window]) > threshold``.
        # At steady state, evenly-spaced emissions at
        # ``interval_seconds`` produce ``1 / interval_seconds`` events
        # per second through ``rate()``. If someone bumps the rule
        # threshold (or slows the emission interval) so that
        # ``1/interval`` no longer clears the threshold, the canary
        # would silently stop tripping the alert and start reporting
        # "did not appear" every night — pointing ops at Alertmanager
        # when the real cause is in the rule file. Fail loudly here
        # instead, naming both files so the fix is obvious.
        safety_factor = 1.5
        for spec in (tasks._WARNING_CANARY, tasks._PAGE_CANARY):
            with self.subTest(alert=spec.alert_name):
                emission_rate = 1.0 / spec.interval_seconds
                required = spec.threshold * safety_factor
                self.assertGreater(
                    emission_rate, required,
                    f"{spec.alert_name}: emission rate "
                    f"{emission_rate:.3f}/s (1 / interval_seconds="
                    f"{spec.interval_seconds}s) does not exceed the "
                    f"rule's threshold {spec.threshold}/s with the "
                    f"{safety_factor}x safety margin needed to clear "
                    f"Prometheus rate-window smoothing. Either lower "
                    f"`interval_seconds` on the canary spec in "
                    f"apps.common.tasks or revisit the threshold in "
                    f"{tasks.RULE_FILE_PATH}.",
                )

    def test_emission_outlasts_for_window(self) -> None:
        # The canary needs to keep emitting failures for at least the
        # rule's ``for:`` + rate window, otherwise the rate drops back
        # below threshold before the ``for:`` countdown completes and
        # the alert never fires — a silent canary regression.
        for spec in (tasks._WARNING_CANARY, tasks._PAGE_CANARY):
            with self.subTest(alert=spec.alert_name):
                emission_seconds = spec.count * spec.interval_seconds
                required = spec.for_seconds + spec.rate_window_seconds
                self.assertGreaterEqual(
                    emission_seconds, required,
                    f"{spec.alert_name}: emission lasts {emission_seconds}s "
                    f"but rule needs sustained pressure for at least "
                    f"{required}s (for + rate window).",
                )

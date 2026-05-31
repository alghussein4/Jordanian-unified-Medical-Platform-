"""Self-guard test for ``ops/check_exported_metrics.py``.

That checker protects Grafana dashboards and Prometheus rules from
referencing metric names the backend stopped exporting. But it leans on
two pieces of bespoke logic that ``promtool`` / Grafana lint never
exercise:

* ``metric_names_in`` — a regex-based PromQL metric-name extractor, and
* a ``prometheus_client`` registry walk that learns the exported names.

If either regresses, the guard fails *open* (a real rename slips through
as a false pass) or *closed* (valid exprs start flagging as false
fails) — and nothing would notice until a real alert silently stopped
firing in production. This test pins the extractor against
representative PromQL and drives the whole checker end-to-end against a
synthetic metrics module + rule/dashboard fixtures, mirroring the way
``test_audit_alert_rule_labels`` guards the sibling label-contract lint.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import textwrap
from pathlib import Path

from django.test import SimpleTestCase

from apps.common import tasks


def _load_check_module():
    """Import ``ops/check_exported_metrics.py`` without putting ops/ on the path."""
    script_path = (
        Path(tasks.__file__).resolve().parents[2]
        / "ops" / "check_exported_metrics.py"
    )
    spec = importlib.util.spec_from_file_location(
        "ops_check_exported_metrics", script_path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CHECK = _load_check_module()


# A standalone metrics module the checker can import. Registration is
# wrapped in try/except so re-importing it across test methods (the
# checker execs it fresh each run, but the global prometheus_client
# REGISTRY persists for the life of the test process) does not raise a
# duplicate-timeseries error — the collector simply stays registered.
SYNTHETIC_METRICS = textwrap.dedent(
    """
    from prometheus_client import Counter

    try:
        Counter(
            "jump_widget_requests_total",
            "Synthetic counter for the exported-metrics checker test.",
            labelnames=("route",),
        )
    except ValueError:
        pass
    """
).strip() + "\n"

# Exported by the synthetic module above: family ``jump_widget_requests``
# plus the ``_total`` / ``_created`` samples prometheus_client appends.
EXPORTED_METRIC = "jump_widget_requests_total"
UNEXPORTED_METRIC = "jump_widget_requests_missing_total"


class MetricNamesInTests(SimpleTestCase):
    """Pin ``metric_names_in`` against representative PromQL shapes."""

    def test_rate_with_label_selector(self):
        expr = 'rate(audit_record_failures_total{service="jump-backend"}[5m])'
        self.assertEqual(
            CHECK.metric_names_in(expr), {"audit_record_failures_total"}
        )

    def test_sum_by_aggregation_drops_grouping_labels(self):
        expr = (
            "sum by (action, entity_type) "
            "(rate(audit_record_failures_total[5m]))"
        )
        self.assertEqual(
            CHECK.metric_names_in(expr), {"audit_record_failures_total"}
        )

    def test_absent_or_increase_multiline_block_scalar(self):
        # The committed RoutingCheckHeartbeatWatchdogAbsent rule uses a
        # YAML block scalar, so the expr arrives multiline with both an
        # absent() and an increase() reference to the same counter.
        expr = (
            "absent(routing_check_heartbeat_watchdog_runs_total"
            '{service="jump-backend"})\n'
            "  or (increase(routing_check_heartbeat_watchdog_runs_total"
            '{service="jump-backend"}[3h]) == 0)\n'
        )
        self.assertEqual(
            CHECK.metric_names_in(expr),
            {"routing_check_heartbeat_watchdog_runs_total"},
        )

    def test_label_value_that_looks_like_a_metric_is_ignored(self):
        # A metric-shaped string inside a label value must not be picked
        # up as a referenced metric — only the real metric name is.
        expr = 'some_metric{service="other_metric_total"}'
        self.assertEqual(CHECK.metric_names_in(expr), {"some_metric"})

    def test_histogram_quantile_keeps_only_the_metric(self):
        expr = (
            "histogram_quantile(0.95, sum by (le) "
            "(rate(request_duration_seconds_bucket[5m])))"
        )
        self.assertEqual(
            CHECK.metric_names_in(expr), {"request_duration_seconds_bucket"}
        )

    def test_functions_aggregators_and_keywords_are_not_metrics(self):
        # Numbers, the [5m] range, the {…} selector, function/aggregator
        # names and the ``or`` keyword should all be stripped, leaving
        # the two genuine metric names.
        expr = (
            'sum(rate(a_total{x="y"}[5m])) or count(b_total) > 0'
        )
        self.assertEqual(CHECK.metric_names_in(expr), {"a_total", "b_total"})


class _CheckerFixtureMixin:
    """Write a synthetic metrics module + ops dirs into a temp tree."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.metrics_path = root / "metrics.py"
        self.metrics_path.write_text(SYNTHETIC_METRICS, encoding="utf-8")
        self.rules_dir = root / "prometheus"
        self.rules_dir.mkdir()
        self.dashboards_dir = root / "grafana"
        self.dashboards_dir.mkdir()

    def _run(self, *flags) -> int:
        argv = [
            *flags,
            "--metrics-module",
            str(self.metrics_path),
            "--rules-dir",
            str(self.rules_dir),
            "--dashboards-dir",
            str(self.dashboards_dir),
        ]
        # main() is chatty on both streams; swallow it so the test log
        # stays readable while still asserting on the exit code.
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            return CHECK.main(argv)

    def _write_rule(self, metric: str) -> None:
        (self.rules_dir / "synthetic_alerts.yml").write_text(
            textwrap.dedent(
                f"""
                groups:
                  - name: jump-synthetic
                    rules:
                      - alert: SyntheticWidgetFailing
                        expr: rate({metric}{{service="jump-backend"}}[5m]) > 0
                        for: 5m
                        labels:
                          severity: warning
                """
            ).strip()
            + "\n",
            encoding="utf-8",
        )

    def _write_dashboard(self, metric: str) -> None:
        dashboard = {
            "title": "Synthetic",
            "panels": [
                {
                    "id": 1,
                    "type": "timeseries",
                    "title": "Synthetic panel",
                    "targets": [
                        {"refId": "A", "expr": f"rate({metric}[5m])"}
                    ],
                }
            ],
        }
        (self.dashboards_dir / "synthetic.json").write_text(
            json.dumps(dashboard), encoding="utf-8"
        )


class CheckerRulesTests(_CheckerFixtureMixin, SimpleTestCase):
    def test_rule_referencing_exported_metric_passes(self):
        self._write_rule(EXPORTED_METRIC)
        self.assertEqual(self._run("--rules"), 0)

    def test_rule_referencing_unexported_metric_fails(self):
        self._write_rule(UNEXPORTED_METRIC)
        self.assertEqual(self._run("--rules"), 1)

    def test_rule_referencing_prometheus_synthetic_metric_passes(self):
        # ``up`` is synthesized by Prometheus for every scrape target and
        # is never exported by the backend ``/metrics`` endpoint, yet
        # scrape-health alerts (absent(up{...})) reference it by design.
        # The checker must treat ``up`` (and the scrape_* / ALERTS
        # families) as available rather than flag it as unexported.
        self._write_rule("up")
        self.assertEqual(self._run("--rules"), 0)

    def test_no_rule_references_is_treated_as_a_regression(self):
        # An empty rules dir means the extractor found nothing to check;
        # the checker must fail rather than report a vacuous success.
        self.assertEqual(self._run("--rules"), 1)


class CheckerDashboardTests(_CheckerFixtureMixin, SimpleTestCase):
    def test_dashboard_referencing_exported_metric_passes(self):
        self._write_dashboard(EXPORTED_METRIC)
        self.assertEqual(self._run("--dashboards"), 0)

    def test_dashboard_referencing_unexported_metric_fails(self):
        self._write_dashboard(UNEXPORTED_METRIC)
        self.assertEqual(self._run("--dashboards"), 1)

#!/usr/bin/env python3
"""Assert every metric name referenced by ops monitoring config is one the
backend actually exports.

``promtool check rules`` and the Grafana panel-PromQL lint both validate
that an expression *parses*. Neither validates that the metric name inside
the expression is one ``apps/common/metrics.py`` still emits. A counter
renamed or removed in the backend leaves a rule or panel that parses
clean but can never match data:

* a Grafana panel quietly shows "No data" forever, and
* a Prometheus alert rule quietly **never fires** — strictly worse than a
  blank panel, because the staging canary may not exercise every rule, so
  the regression can hide until the alert is needed and isn't there.

This is the shared backend for both checks. It walks the live
``prometheus_client`` ``REGISTRY`` (after importing the backend metrics
module) to learn exactly which metric family / sample names the backend
will expose at ``/api/v1/metrics``, then extracts the metric-name
references from:

* every panel target ``expr`` in every dashboard under ``grafana/*.json``
  (``--dashboards``), and
* every rule ``expr`` (alert *and* recording rules) in every Prometheus
  rule file under ``prometheus/`` (``--rules``).

Any referenced name that is not in the exported set fails the check. With
neither flag both sources are checked.

Reproduce locally (from the repo root):

    pip install prometheus-client==0.20.0 PyYAML==6.0.3
    python jump/backend/ops/check_exported_metrics.py --rules

Exit code: 0 when every reference is exported, 1 otherwise (or on a
configuration error such as an empty registry or no references found).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
import re
import sys

import yaml


OPS_DIR = pathlib.Path(__file__).resolve().parent
BACKEND_DIR = OPS_DIR.parent
DEFAULT_METRICS_MODULE = BACKEND_DIR / "apps" / "common" / "metrics.py"
DEFAULT_DASHBOARD_DIR = OPS_DIR / "grafana"
DEFAULT_RULES_DIR = OPS_DIR / "prometheus"


# prometheus_client only materializes per-label samples once ``.labels(...)``
# is called, so a freshly-imported labeled Counter has an empty
# ``family.samples``. Deriving sample names from the family type instead
# means the assertion matches what the backend will expose at runtime once
# the first observation hits, without us having to know each counter's
# label set.
TYPE_SUFFIXES = {
    "counter": ("_total", "_created"),
    "gauge": ("",),
    "histogram": ("_bucket", "_count", "_sum", "_created"),
    "summary": ("", "_count", "_sum", "_created"),
    "info": ("_info",),
    "stateset": ("",),
    "gaugehistogram": ("_bucket", "_gcount", "_gsum"),
    "unknown": ("",),
}


# Strip the parts of a PromQL expression that cannot contain a metric-name
# reference (string literals, label-selector blocks, range selectors,
# aggregation modifier clauses), tokenize what remains, and subtract the
# PromQL keyword / function / aggregator names. What is left is the
# metric-name references.
PROMQL_FUNCTIONS = {
    "abs", "absent", "absent_over_time", "ceil", "changes",
    "clamp", "clamp_max", "clamp_min", "day_of_month",
    "day_of_week", "day_of_year", "days_in_month", "delta",
    "deriv", "exp", "floor", "histogram_avg", "histogram_count",
    "histogram_fraction", "histogram_quantile", "histogram_stddev",
    "histogram_stdvar", "histogram_sum", "holt_winters", "hour",
    "idelta", "increase", "irate", "label_join", "label_replace",
    "last_over_time", "ln", "log10", "log2", "minute", "month",
    "predict_linear", "present_over_time", "rate", "resets",
    "round", "scalar", "sgn", "sort", "sort_desc", "sqrt",
    "stddev_over_time", "stdvar_over_time", "time", "timestamp",
    "vector", "year", "avg_over_time", "min_over_time",
    "max_over_time", "sum_over_time", "count_over_time",
    "quantile_over_time",
}
PROMQL_AGGREGATORS = {
    "sum", "min", "max", "avg", "group", "stddev", "stdvar",
    "count", "count_values", "bottomk", "topk", "quantile",
}
PROMQL_KEYWORDS = {
    "by", "without", "on", "ignoring", "group_left", "group_right",
    "offset", "bool", "and", "or", "unless", "if", "Inf", "NaN",
}
NON_METRIC = PROMQL_FUNCTIONS | PROMQL_AGGREGATORS | PROMQL_KEYWORDS


# Metrics Prometheus itself synthesizes — never exported by any backend
# ``/metrics`` endpoint, but always available to rules and dashboards:
#   * ``up`` and the ``scrape_*`` family are emitted by Prometheus for every
#     scrape target, so scrape-health alerts (target down / absent, e.g.
#     ``absent(up{job="..."})``) reference them by design.
#   * ``ALERTS`` / ``ALERTS_FOR_STATE`` are produced by the alerting engine.
# Without this exemption a legitimate scrape-down alert would be reported as
# referencing an "unexported" metric and fail the lint, which is exactly the
# kind of false positive that would pressure someone to weaken the check.
PROMETHEUS_SYNTHETIC_METRICS = {
    "up",
    "scrape_duration_seconds",
    "scrape_samples_scraped",
    "scrape_samples_post_metric_relabeling",
    "scrape_series_added",
    "scrape_timeout_seconds",
    "ALERTS",
    "ALERTS_FOR_STATE",
}

MODIFIER_CLAUSE = re.compile(
    r"\b(?:by|without|on|ignoring|group_left|group_right)\s*\([^)]*\)"
)


def metric_names_in(expr: str) -> set[str]:
    # Drop string literals first so a metric-shaped substring inside a
    # label value (e.g. service="some_metric_total") can't pose as a
    # referenced metric.
    stripped = re.sub(r'"[^"]*"', "", expr)
    stripped = re.sub(r"'[^']*'", "", stripped)
    # Label selectors {foo="bar"} hold label names, not metric names.
    stripped = re.sub(r"\{[^}]*\}", "", stripped)
    # Range selectors [5m] hold durations.
    stripped = re.sub(r"\[[^\]]*\]", "", stripped)
    # Aggregation modifier label lists hold label names.
    stripped = MODIFIER_CLAUSE.sub("", stripped)
    tokens = set(re.findall(r"[a-zA-Z_:][a-zA-Z0-9_:]*", stripped))
    return {t for t in tokens if t not in NON_METRIC}


def load_exported_metric_names(metrics_path: pathlib.Path) -> set[str]:
    """Import the backend metrics module and return every metric family /
    sample name it will expose at ``/api/v1/metrics``.

    Importing the module directly (rather than grepping for ``Counter(``)
    means the assertion is against the real ``prometheus_client``
    family/sample names — including the implicit ``_total`` / ``_created``
    samples ``prometheus_client`` appends — so the check matches what
    Prometheus would actually scrape.
    """
    spec = importlib.util.spec_from_file_location(
        "jump_backend_metrics", metrics_path
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    from prometheus_client import REGISTRY  # noqa: E402

    exported: set[str] = set()
    for family in REGISTRY.collect():
        exported.add(family.name)
        for sample in family.samples:
            exported.add(sample.name)
        for suffix in TYPE_SUFFIXES.get(family.type, ("",)):
            exported.add(family.name + suffix)
    return exported


def _walk_panels(panels):
    # Grafana panels can nest inside row panels (panel.type == "row" with
    # its own panels[]). Walk recursively so nothing slips past the check
    # just because someone grouped panels under a row later.
    for panel in panels or []:
        yield panel
        yield from _walk_panels(panel.get("panels"))


def dashboard_references(dashboard_dir: pathlib.Path) -> list[dict]:
    """Return one record per (panel target expr, metric name) across every
    dashboard JSON under ``dashboard_dir``.
    """
    references: list[dict] = []
    for dashboard_path in sorted(dashboard_dir.glob("*.json")):
        dashboard = json.loads(dashboard_path.read_text())
        for panel in _walk_panels(dashboard.get("panels")):
            for target in panel.get("targets") or []:
                expr = target.get("expr")
                if not expr or not isinstance(expr, str):
                    continue
                location = (
                    f"panel #{panel.get('id', '?')} "
                    f"{panel.get('title', '<untitled>')!r} "
                    f"[{target.get('refId', '?')}]"
                )
                for metric in sorted(metric_names_in(expr)):
                    references.append(
                        {
                            "file": dashboard_path,
                            "location": location,
                            "expr": expr,
                            "metric": metric,
                        }
                    )
    return references


def _is_rule_file(doc: object) -> bool:
    """A Prometheus *rule* file has a top-level ``groups`` list. Sibling
    configs (``scrape.yml`` / ``remote_write.yml``) use different top-level
    keys, so this skips them without an explicit allow-list to maintain.
    """
    return isinstance(doc, dict) and isinstance(doc.get("groups"), list)


def rule_references(rules_dir: pathlib.Path) -> list[dict]:
    """Return one record per (rule expr, metric name) across every alert
    and recording rule in every Prometheus rule file under ``rules_dir``.
    """
    references: list[dict] = []
    for path in sorted([*rules_dir.glob("*.yml"), *rules_dir.glob("*.yaml")]):
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            # Malformed YAML is the parse job's failure to report; here we
            # only care about rule files we can read.
            continue
        if not _is_rule_file(doc):
            continue
        for group in doc.get("groups") or []:
            if not isinstance(group, dict):
                continue
            group_name = group.get("name", "<unnamed>")
            for rule in group.get("rules") or []:
                if not isinstance(rule, dict):
                    continue
                expr = rule.get("expr")
                if not expr or not isinstance(expr, str):
                    continue
                # Alert rules carry ``alert``, recording rules ``record`` —
                # both have an ``expr`` and both are checked.
                name = rule.get("alert") or rule.get("record") or "<unnamed>"
                kind = "alert" if rule.get("alert") else "recording"
                location = f"group {group_name!r} {kind} rule {name!r}"
                for metric in sorted(metric_names_in(expr)):
                    references.append(
                        {
                            "file": path,
                            "location": location,
                            "expr": expr,
                            "metric": metric,
                        }
                    )
    return references


def _print_exported(exported: set[str]) -> None:
    print(f"Backend exports {len(exported)} metric name(s):")
    for name in sorted(exported):
        print(f"  - {name}")


def check_references(
    references: list[dict], exported: set[str], *, source: str, origin: str
) -> bool:
    """Print the references found and report any that are not exported.

    Returns ``True`` on success, ``False`` on failure. ``source`` names the
    kind being checked (for log lines); ``origin`` is the directory checked
    (for the empty-references error).
    """
    if not references:
        print(
            f"::error::No metric-name references extracted from any {source} "
            f"under {origin}. Either there are no PromQL expressions there "
            "(covered by the sibling parse job) or the extractor regressed.",
            file=sys.stderr,
        )
        return False

    print(f"\nFound {len(references)} {source} metric reference(s):")
    for ref in references:
        print(f"  {ref['file'].name}: {ref['location']} -> {ref['metric']}")

    missing = [
        r
        for r in references
        if r["metric"] not in exported
        and r["metric"] not in PROMETHEUS_SYNTHETIC_METRICS
    ]
    if missing:
        print(
            f"\n::error::{source.capitalize()}(s) reference metric(s) the "
            "backend does not export. Either the metric was renamed / removed "
            "in apps/common/metrics.py and the reference needs to follow, or "
            "the reference typo'd the metric name:",
            file=sys.stderr,
        )
        for ref in missing:
            print(
                f"::error file={ref['file']}::{ref['location']} references "
                f"unknown metric {ref['metric']!r} in expr: {ref['expr']}",
                file=sys.stderr,
            )
        return False

    print(f"\nAll referenced {source} metrics are exported by the backend.")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dashboards",
        action="store_true",
        help="Check Grafana dashboard panel expressions.",
    )
    parser.add_argument(
        "--rules",
        action="store_true",
        help="Check Prometheus alert/recording rule expressions.",
    )
    parser.add_argument(
        "--metrics-module",
        type=pathlib.Path,
        default=DEFAULT_METRICS_MODULE,
        help="Path to the backend metrics module to import.",
    )
    parser.add_argument(
        "--dashboards-dir",
        type=pathlib.Path,
        default=DEFAULT_DASHBOARD_DIR,
        help="Directory of Grafana dashboard JSON files.",
    )
    parser.add_argument(
        "--rules-dir",
        type=pathlib.Path,
        default=DEFAULT_RULES_DIR,
        help="Directory of Prometheus rule files.",
    )
    args = parser.parse_args(argv)

    # With neither flag, check both — the script defaults to the broadest
    # guarantee so a forgotten flag never silently narrows coverage.
    check_dashboards = args.dashboards or not (args.dashboards or args.rules)
    check_rules = args.rules or not (args.dashboards or args.rules)

    exported = load_exported_metric_names(args.metrics_module)
    if not exported:
        print(
            "::error::Backend metrics registry is empty — did "
            f"{args.metrics_module} fail to import its Counter declarations?",
            file=sys.stderr,
        )
        return 1
    _print_exported(exported)

    ok = True
    if check_dashboards:
        ok = check_references(
            dashboard_references(args.dashboards_dir),
            exported,
            source="dashboard panel",
            origin=f"{args.dashboards_dir}/*.json",
        ) and ok
    if check_rules:
        ok = check_references(
            rule_references(args.rules_dir),
            exported,
            source="rule",
            origin=f"{args.rules_dir}/",
        ) and ok

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Celery tasks for the ``common`` app.

The only tasks here are the staging audit-alert canaries. They are
registered via the Celery Beat schedule in ``jump/settings_staging.py``
**only** — never in prod settings, because the underlying
``force_audit_failure`` management command intentionally drops audit
rows.

The canaries close the gap between quarterly fire drills: they run
nightly in staging, drive each alert's threshold, and assert the
corresponding alert fires (and resolves) within the windows documented
in ``jump/backend/ops/README.md`` ("Staging canary"). Two variants ship:

- ``run_audit_alert_canary`` drives the warning threshold and asserts
  ``AuditRecordFailuresWarning`` with ``action="canary.warning"``.
- ``run_audit_alert_page_canary`` drives the page threshold and
  asserts ``AuditRecordFailuresPage`` with ``action="canary.page"``.

On any assertion failure either task posts to the drill channel webhook
(never the real pager — this is staging) with the failing assertion and
a link back to the staging Alertmanager so the on-call lead can decide
whether to run the full drill before the next prod deploy of alert
config.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import math
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Mapping

import yaml
from celery import shared_task
from django.conf import settings
from django.core.management import call_command

from apps.common.alertmanager_routing import (
    PAGE_CANARY_ALERT_LABELS,
    WARNING_CANARY_ALERT_LABELS,
    Dispatch,
    check_canary_routing,
    check_page_canary_routing,
    check_warning_canary_routing,
    load_config_with_lines,
)
from apps.common.metrics import (
    audit_canary_webhook_failures_total,
    routing_check_heartbeat_watchdog_runs_total,
    staging_alertmanager_probe_webhook_failures_total,
    staging_metrics_scraper_probe_webhook_failures_total,
    staging_prometheus_probe_webhook_failures_total,
)
from apps.common.scrape_canary import arm_scrape_failure, disarm_scrape_failure
from django.core.cache import cache

logger = logging.getLogger(__name__)


# How often to poll Alertmanager while waiting on the assertions below.
_POLL_INTERVAL_SECONDS = 30


# Path to the Prometheus rule file that the canary asserts against. The
# canary's deadlines, alert names, severity labels and emission shape
# are all derived from this file at module-load time so a change to the
# rule (e.g. a tuned ``for:`` window or a renamed alert) cannot drift
# silently away from the canary that exists to prove the rule still
# fires — which is the whole point of the canary.
RULE_FILE_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "ops" / "prometheus" / "audit_alerts.yml"
)


_DURATION_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
_DURATION_RE = re.compile(r"^(\d+)([smhd])$")
# Pulls the ``[5m]`` window out of a Prometheus ``rate(metric[window])``
# expression. The window is the second piece of context (alongside
# ``for:``) the canary needs to size its appear / resolve deadlines.
_RATE_WINDOW_RE = re.compile(r"\brate\s*\(\s*[^)\[]+\[\s*(\d+[smhd])\s*\]\s*\)")
# Pulls the numeric threshold out of a ``... > <number>`` Prometheus
# expression. Mirrored onto the canary spec so a conformance test can
# prove the configured emission rate would actually drive the rate
# above the threshold; a silent threshold bump (e.g. ``> 0.1`` →
# ``> 1.0``) is exactly the drift this catches.
_THRESHOLD_RE = re.compile(r">\s*(\d+(?:\.\d+)?)\s*$")
# Pulls the lookback window out of a range-vector deadman expression
# like ``max_over_time(up{...}[15m]) == 0``. The metrics-scrape deadman
# rule the scrape canary mirrors has no ``rate()`` and no numeric
# threshold; its only tunable is this window, which sizes how long a
# scrape must stay down before the alert fires (and therefore how long
# the canary must hold the scrape failed before asserting).
_RANGE_WINDOW_RE = re.compile(r"\[\s*(\d+[smhd])\s*\]")
# Pulls the ``job="..."`` selector out of an ``up{job="..."}`` deadman
# expression so the scrape canary's pre-arm health check queries the
# exact job the rule fires on rather than a hand-maintained copy.
_UP_JOB_RE = re.compile(r'\bjob\s*=\s*"([^"]+)"')


def _parse_prom_duration(raw: str) -> int:
    """Parse a single-unit Prometheus duration like ``10m`` into seconds.

    Prometheus rule files in this repo only use one-unit durations
    (``30s``, ``5m``, ``10m``); compound forms like ``1h30m`` are not
    used and intentionally not supported — if one shows up, fail loudly
    at import time rather than silently truncating it.
    """
    m = _DURATION_RE.match(raw.strip())
    if not m:
        raise ValueError(
            f"Unsupported Prometheus duration {raw!r}; expected a single "
            f"unit like '30s', '5m', '10m'."
        )
    return int(m.group(1)) * _DURATION_UNITS[m.group(2)]


@dataclasses.dataclass(frozen=True)
class _RuleSpec:
    """Subset of a Prometheus alert rule the canary depends on."""

    alert_name: str
    severity: str
    for_seconds: int
    rate_window_seconds: int
    threshold: float
    labels: dict[str, str]


def _load_rule_spec(alert_name: str, *, path: Path = RULE_FILE_PATH) -> _RuleSpec:
    """Read ``audit_alerts.yml`` and return the named rule.

    Raises ``RuntimeError`` if the file is missing, malformed, or does
    not contain the requested alert with the fields the canary needs.
    Surfacing these as import-time errors is deliberate: the canary
    cannot do its job without a rule to mirror.
    """
    try:
        with path.open("r", encoding="utf-8") as fh:
            doc = yaml.safe_load(fh)
    except OSError as exc:
        raise RuntimeError(
            f"Audit-alert canary cannot read its source-of-truth rule "
            f"file at {path}: {exc}"
        ) from exc

    for group in (doc or {}).get("groups", []) or []:
        for rule in group.get("rules", []) or []:
            if rule.get("alert") != alert_name:
                continue
            labels = dict(rule.get("labels") or {})
            severity = labels.get("severity")
            for_raw = rule.get("for")
            expr = rule.get("expr") or ""
            if not severity or not for_raw or not expr:
                raise RuntimeError(
                    f"Rule {alert_name!r} in {path} is missing one of the "
                    f"fields the canary needs (severity label, `for:`, "
                    f"`expr:`)."
                )
            rate_match = _RATE_WINDOW_RE.search(expr)
            if not rate_match:
                raise RuntimeError(
                    f"Rule {alert_name!r} expression has no `rate(...[N])` "
                    f"window the canary can mirror: {expr!r}."
                )
            threshold_match = _THRESHOLD_RE.search(expr)
            if not threshold_match:
                raise RuntimeError(
                    f"Rule {alert_name!r} expression has no trailing "
                    f"`> <number>` threshold the canary can mirror: "
                    f"{expr!r}."
                )
            return _RuleSpec(
                alert_name=alert_name,
                severity=severity,
                for_seconds=_parse_prom_duration(for_raw),
                rate_window_seconds=_parse_prom_duration(rate_match.group(1)),
                threshold=float(threshold_match.group(1)),
                labels=labels,
            )
    raise RuntimeError(
        f"Rule {alert_name!r} not found in {path}; the canary cannot "
        f"verify an alert that does not exist. If the rule was renamed, "
        f"update apps.common.tasks to mirror the new name."
    )


@dataclasses.dataclass(frozen=True)
class _CanarySpec:
    """Parameterised canary configuration.

    One instance per alert rule the canary covers. ``alert_name``,
    ``severity``, ``for_seconds`` and ``rate_window_seconds`` are
    mirrored from the Prometheus rule file at module load — see
    ``_build_canary_spec`` — so any tuning of the rule automatically
    flows through to the canary's deadlines, label expectations, and
    emission duration. Only the values the rule file does NOT carry
    (which action label to drive, how aggressively to emit, how much
    safety margin to give the rate to climb past a numeric threshold)
    live on the spec itself.
    """

    action: str
    entity_type: str
    alert_name: str
    severity: str
    # Mirrored from the Prometheus rule. Drift here is exactly what
    # ``test_audit_canary.RuleConformanceTests`` exists to catch.
    for_seconds: int
    rate_window_seconds: int
    # Numeric threshold the rate must exceed for the rule to fire
    # (``> 0`` for warning, ``> 0.1`` for page). Mirrored so the
    # conformance test can prove the configured emission rate would
    # actually clear it — bumping ``> 0.1`` to ``> 1.0`` without
    # adjusting ``interval_seconds`` would otherwise silently turn
    # every nightly run into a "did not appear" false alarm.
    threshold: float
    # Spacing between emitted failures. The number of failures is
    # derived (see ``count``) so emission always lasts at least the
    # rule's ``for:`` window plus its rate window plus a safety margin,
    # even after the rule is retuned.
    interval_seconds: int
    # Extra wall-clock budget on top of ``for + rate_window`` to absorb
    # Prometheus' 30s evaluation cadence plus, for page-severity rules
    # with a non-zero threshold, the time the rate needs to climb past
    # that threshold before the ``for:`` countdown begins.
    appear_safety_seconds: int
    # Extra wall-clock budget on top of ``rate_window`` (the time the
    # rate window needs to drain back to zero once emission stops)
    # before declaring the alert "stuck firing".
    resolve_safety_seconds: int
    # Extra time on top of ``for + rate_window`` that emission should
    # cover, so the threshold stays driven for the full ``for:`` plus
    # a bit beyond — protects against off-by-one evaluation timing.
    emission_safety_seconds: int = 2 * 60

    @property
    def count(self) -> int:
        """Number of failures to emit.

        Derived from the rule's ``for:`` and rate window so that
        bumping ``for: 10m`` → ``for: 25m`` automatically grows the
        emission, instead of the canary silently giving up halfway
        through the new ``for:`` window.
        """
        needed = (
            self.for_seconds
            + self.rate_window_seconds
            + self.emission_safety_seconds
        )
        return max(1, math.ceil(needed / self.interval_seconds))

    @property
    def appear_deadline_seconds(self) -> int:
        """Wall-clock budget for the alert to appear in Alertmanager.

        Anchored to the FIRST emitted failure (see ``_run_canary``).
        """
        return (
            self.for_seconds
            + self.rate_window_seconds
            + self.appear_safety_seconds
        )

    @property
    def resolve_deadline_seconds(self) -> int:
        """Wall-clock budget for the alert to resolve after the last failure."""
        return self.rate_window_seconds + self.resolve_safety_seconds


# Safety factor applied to the parsed rule threshold when sizing the
# emission interval. The conformance test only demands the steady-state
# emission rate (``1 / interval_seconds``) clear ``threshold * 1.5``;
# we aim higher here because the *transient* rate while the rate window
# is filling up is well below the steady state, and we want the
# ``for:`` countdown to start promptly rather than only once the window
# is fully saturated. Encoded as a constant so a future operator only
# has to reason about "is 5x headroom still enough?", not recompute an
# interval per rule.
_EMISSION_SAFETY_FACTOR = 5.0


def _derive_interval_seconds(
    *,
    threshold: float,
    rate_window_seconds: int,
    safety_factor: float = _EMISSION_SAFETY_FACTOR,
) -> int:
    """Derive a safe emission interval from the rule's threshold + rate window.

    The Prometheus rule fires when
    ``rate(audit_record_failures_total[rate_window]) > threshold``. At
    steady state, evenly-spaced emissions at interval ``I`` produce a
    rate of ``1/I`` events per second through ``rate()``. To clear the
    threshold with headroom we need ``1/I > threshold * safety_factor``,
    i.e. ``I < 1 / (threshold * safety_factor)`` — so we floor that to
    the largest integer interval that still satisfies the inequality.

    Two edge cases:

    - ``threshold == 0`` (warning rule today): the inequality is
      trivially satisfied by any positive emission rate, so we fall
      back to the rate-window-derived cap below.
    - Even with a non-zero threshold, we never want to emit so slowly
      that the rate window sees only a handful of samples — that makes
      the steady-state assumption fragile against the first missed
      tick. Cap the interval at ``rate_window_seconds // 10`` so the
      window always sees at least ~10 emissions.
    """
    max_interval = max(1, rate_window_seconds // 10)
    if threshold <= 0:
        return max_interval
    required_rate = threshold * safety_factor
    interval = max(1, math.floor(1.0 / required_rate))
    return min(interval, max_interval)


def _build_canary_spec(
    *,
    rule_alert_name: str,
    action: str,
    appear_safety_seconds: int,
    resolve_safety_seconds: int,
    entity_type: str = "CanaryEntity",
) -> _CanarySpec:
    rule = _load_rule_spec(rule_alert_name)
    return _CanarySpec(
        action=action,
        entity_type=entity_type,
        alert_name=rule.alert_name,
        severity=rule.severity,
        for_seconds=rule.for_seconds,
        rate_window_seconds=rule.rate_window_seconds,
        threshold=rule.threshold,
        # Derived from the parsed rule rather than hand-tuned per spec
        # so an operator editing only ``audit_alerts.yml`` (e.g.
        # bumping the page threshold from 0.1 to 1.0) does not also
        # have to recompute a safe interval here. ``_derive_interval_seconds``
        # owns the safety-margin reasoning; the conformance test in
        # ``test_audit_canary.RuleConformanceTests`` still guards the
        # arithmetic.
        interval_seconds=_derive_interval_seconds(
            threshold=rule.threshold,
            rate_window_seconds=rule.rate_window_seconds,
        ),
        appear_safety_seconds=appear_safety_seconds,
        resolve_safety_seconds=resolve_safety_seconds,
    )


# Warning rule: ``rate(...[5m]) > 0 for: 10m``. The threshold is zero,
# so any single failure inside the rate window drives the expression
# above the threshold immediately — the appear budget only needs to
# cover ``for + rate_window + Prometheus' 30s evaluation jitter``.
_WARNING_CANARY = _build_canary_spec(
    rule_alert_name="AuditRecordFailuresWarning",
    action="canary.warning",
    appear_safety_seconds=30,
    # 5 min on top of the rate window: matches the README runbook's
    # "if it hasn't cleared in 10 min, escalate" guidance for the
    # warning rule and leaves room for one missed evaluation tick.
    resolve_safety_seconds=5 * 60,
)

# Page rule: ``rate(...[5m]) > 0.1 for: 5m``. Unlike the warning, the
# rate has to climb past a NON-zero threshold before the ``for:``
# countdown starts. At the page canary's derived emission rate the rate
# window crosses the threshold after roughly one minute of emission, so
# the appear budget needs an extra ~5 min of climb headroom on top of
# ``for + rate_window``.
_PAGE_CANARY = _build_canary_spec(
    rule_alert_name="AuditRecordFailuresPage",
    action="canary.page",
    appear_safety_seconds=5 * 60,
    resolve_safety_seconds=5 * 60,
)


# Public aliases for the warning canary's labels. Tests assert on these
# instead of repeating the literal strings, so a rename in the rule
# file flows through one place.
CANARY_ALERT_NAME = _WARNING_CANARY.alert_name
CANARY_SEVERITY = _WARNING_CANARY.severity
CANARY_ACTION = _WARNING_CANARY.action
CANARY_ENTITY_TYPE = _WARNING_CANARY.entity_type


# ── Metrics-scrape deadman canary ─────────────────────────────────────────
# The audit canaries above prove the *audit-emission* alerts fire. This
# separate canary proves the *scrape deadman* alert (MetricsScrapeFailing)
# fires — i.e. that "the scraper itself broke" is loud, not silent. The
# scrape deadman rule has a fundamentally different shape from the audit
# rules (it watches Prometheus' synthetic ``up`` series with
# ``max_over_time(up{...}[15m]) == 0``, with no ``rate()`` and no numeric
# threshold), so it needs its own spec/loader rather than reusing
# ``_RuleSpec``/``_load_rule_spec``.


@dataclasses.dataclass(frozen=True)
class _ScrapeRuleSpec:
    """Subset of a scrape-deadman alert rule the scrape canary depends on."""

    alert_name: str
    severity: str
    for_seconds: int
    window_seconds: int
    job: str
    labels: dict[str, str]


def _load_scrape_rule_spec(
    alert_name: str, *, path: Path = RULE_FILE_PATH
) -> _ScrapeRuleSpec:
    """Read ``audit_alerts.yml`` and return the named scrape-deadman rule.

    Like :func:`_load_rule_spec` but for the ``up``-based deadman rules:
    instead of a ``rate(...[window]) > threshold`` shape it expects a
    range-vector window (``...[15m]``) and an ``up{job="..."}`` selector,
    and extracts the lookback window + scrape job the canary needs.

    Raises ``RuntimeError`` at import time if the rule is missing or no
    longer parseable — the canary cannot mirror a rule it cannot read.
    """
    try:
        with path.open("r", encoding="utf-8") as fh:
            doc = yaml.safe_load(fh)
    except OSError as exc:
        raise RuntimeError(
            f"Metrics-scrape canary cannot read its source-of-truth rule "
            f"file at {path}: {exc}"
        ) from exc

    for group in (doc or {}).get("groups", []) or []:
        for rule in group.get("rules", []) or []:
            if rule.get("alert") != alert_name:
                continue
            labels = dict(rule.get("labels") or {})
            severity = labels.get("severity")
            for_raw = rule.get("for")
            expr = rule.get("expr") or ""
            if not severity or for_raw is None or not expr:
                raise RuntimeError(
                    f"Rule {alert_name!r} in {path} is missing one of the "
                    f"fields the scrape canary needs (severity label, "
                    f"`for:`, `expr:`)."
                )
            window_match = _RANGE_WINDOW_RE.search(expr)
            if not window_match:
                raise RuntimeError(
                    f"Rule {alert_name!r} expression has no `[N]` range "
                    f"window the scrape canary can mirror: {expr!r}."
                )
            job_match = _UP_JOB_RE.search(expr)
            if not job_match:
                raise RuntimeError(
                    f"Rule {alert_name!r} expression has no `job=\"...\"` "
                    f"selector the scrape canary can target: {expr!r}."
                )
            return _ScrapeRuleSpec(
                alert_name=alert_name,
                severity=severity,
                for_seconds=_parse_prom_duration(for_raw),
                window_seconds=_parse_prom_duration(window_match.group(1)),
                job=job_match.group(1),
                labels=labels,
            )
    raise RuntimeError(
        f"Rule {alert_name!r} not found in {path}; the scrape canary "
        f"cannot verify an alert that does not exist. If the rule was "
        f"renamed, update apps.common.tasks to mirror the new name."
    )


@dataclasses.dataclass(frozen=True)
class _ScrapeCanarySpec:
    """Parameterised metrics-scrape canary configuration.

    ``alert_name``, ``severity``, ``for_seconds``, ``window_seconds`` and
    ``job`` are mirrored from the Prometheus rule file at module load (see
    ``_build_scrape_canary_spec``) so retuning the rule flows through to
    the canary's deadlines automatically. Only the safety margins live on
    the spec itself.
    """

    alert_name: str
    severity: str
    # Mirrored from the rule. Drift here is what the conformance tests in
    # ``test_metrics_scrape_canary`` exist to catch.
    for_seconds: int
    window_seconds: int
    job: str
    # Extra wall-clock budget on top of ``window + for`` to absorb the
    # time the last good ``up`` sample needs to age out of the
    # ``max_over_time`` window plus Prometheus' 30s evaluation cadence
    # and one scrape interval of jitter.
    appear_safety_seconds: int
    # Wall-clock budget for the alert to resolve once the scrape is
    # restored. ``max_over_time(up[window]) == 0`` becomes non-zero the
    # moment a single successful scrape lands, so this only needs to
    # cover a scrape interval + eval cadence.
    resolve_deadline_seconds: int
    # Extra time the failure injection stays armed beyond the appear
    # deadline, as a backstop so a slow Alertmanager poll cannot let the
    # injection lapse mid-assertion. The TTL is the auto-heal ceiling if
    # the task crashes before disarming.
    arm_buffer_seconds: int = 2 * 60

    @property
    def appear_deadline_seconds(self) -> int:
        """Wall-clock budget for the alert to appear, anchored to arming."""
        return self.window_seconds + self.for_seconds + self.appear_safety_seconds

    @property
    def arm_ttl_seconds(self) -> int:
        """How long the failure injection self-heals after, worst case."""
        return self.appear_deadline_seconds + self.arm_buffer_seconds


def _build_scrape_canary_spec(
    *,
    rule_alert_name: str,
    appear_safety_seconds: int,
    resolve_deadline_seconds: int,
) -> _ScrapeCanarySpec:
    rule = _load_scrape_rule_spec(rule_alert_name)
    return _ScrapeCanarySpec(
        alert_name=rule.alert_name,
        severity=rule.severity,
        for_seconds=rule.for_seconds,
        window_seconds=rule.window_seconds,
        job=rule.job,
        appear_safety_seconds=appear_safety_seconds,
        resolve_deadline_seconds=resolve_deadline_seconds,
    )


# MetricsScrapeFailing: ``max_over_time(up{job="..."}[15m]) == 0 for: 0m``.
# The alert can only fire once the LAST successful scrape ages out of the
# 15m window, so the appear budget is ``window + for`` plus headroom for
# Prometheus' 30s group eval cadence and one scrape interval of jitter.
# 5 min of headroom keeps the total appear budget at ~20m (the top of the
# "~15-20m" target) without tolerating a real window/`for:` widening.
_METRICS_SCRAPE_CANARY = _build_scrape_canary_spec(
    rule_alert_name="MetricsScrapeFailing",
    appear_safety_seconds=5 * 60,
    # Once disarmed, the next successful scrape sets up=1 and clears the
    # alert within a scrape interval + eval cadence; 5 min is generous.
    resolve_deadline_seconds=5 * 60,
)

# Public aliases mirrored from the rule file so tests reference one place.
SCRAPE_CANARY_ALERT_NAME = _METRICS_SCRAPE_CANARY.alert_name
SCRAPE_CANARY_SEVERITY = _METRICS_SCRAPE_CANARY.severity
SCRAPE_CANARY_JOB = _METRICS_SCRAPE_CANARY.job


def _alertmanager_base_url() -> str | None:
    return getattr(settings, "STAGING_ALERTMANAGER_URL", None)


def _drill_webhook_url() -> str | None:
    return getattr(settings, "STAGING_DRILL_WEBHOOK_URL", None)


def _prometheus_base_url() -> str | None:
    return getattr(settings, "STAGING_PROMETHEUS_URL", None)


# Prometheus scrape job name(s) that expose ``audit_record_failures_total``.
# Mirror the ``service``/``job`` label(s) the rule expression filters on
# (see ``ops/prometheus/audit_alerts.yml``). Today every covered rule
# filters on a single ``service="jump-backend"`` target, but a rule can
# grow to span more services (e.g. ``service=~"jump-backend|jump-worker"``)
# — when it does, the canary must verify EVERY one of them, otherwise a
# dead target the rule covers would let the canary pass while the audit
# metric never rises for that service. Kept overridable via settings so a
# staging Prometheus that uses different ``job:`` names in its scrape
# config can point the canary at the right targets without a code change.
_DEFAULT_PROMETHEUS_SCRAPE_JOBS: tuple[str, ...] = ("jump-backend",)


def _normalize_scrape_jobs(raw: Any) -> tuple[str, ...]:
    """Coerce a settings value into an ordered, de-duplicated job tuple.

    Accepts either a comma-separated string (``"jump-backend,jump-worker"``)
    or any iterable of names. Blank entries are dropped and order is
    preserved so the failure messages list jobs deterministically.
    """
    if raw is None:
        return ()
    if isinstance(raw, str):
        parts = [p.strip() for p in raw.split(",")]
    else:
        try:
            parts = [str(p).strip() for p in raw]
        except TypeError:
            parts = [str(raw).strip()]
    ordered: list[str] = []
    for part in parts:
        if part and part not in ordered:
            ordered.append(part)
    return tuple(ordered)


def _prometheus_scrape_jobs() -> tuple[str, ...]:
    """Return the Prometheus scrape job(s) the canary must verify.

    Resolution order:

      1. ``STAGING_PROMETHEUS_SCRAPE_JOBS`` — a list/tuple or a
         comma-separated string of job names, for rules that span more
         than one service.
      2. ``STAGING_PROMETHEUS_SCRAPE_JOB`` — a single job name, kept for
         backwards compatibility with deployments wired up before the
         plural form existed.
      3. ``_DEFAULT_PROMETHEUS_SCRAPE_JOBS`` (``jump-backend``).
    """
    jobs = _normalize_scrape_jobs(
        getattr(settings, "STAGING_PROMETHEUS_SCRAPE_JOBS", None)
    )
    if jobs:
        return jobs
    jobs = _normalize_scrape_jobs(
        getattr(settings, "STAGING_PROMETHEUS_SCRAPE_JOB", None)
    )
    if jobs:
        return jobs
    return _DEFAULT_PROMETHEUS_SCRAPE_JOBS


def _scrape_job_selector(jobs: tuple[str, ...]) -> str:
    """Build the ``up{job=...}`` selector for one or many jobs.

    A single job uses an exact matcher (``up{job="jump-backend"}``); two
    or more use a regex alternation (``up{job=~"jump-backend|jump-worker"}``)
    so a single Prometheus query covers every target.
    """
    if len(jobs) == 1:
        return f'up{{job="{jobs[0]}"}}'
    return 'up{job=~"' + "|".join(jobs) + '"}'


def _format_job_list(jobs: tuple[str, ...]) -> str:
    """Render jobs as ``job="a", job="b"`` for human-readable messages."""
    return ", ".join(f'job="{job}"' for job in jobs)


def _check_scrape_target_health() -> tuple[bool, str]:
    """Confirm Prometheus is actively scraping every metrics endpoint.

    The whole canary mechanism assumes Prometheus is scraping
    ``/api/v1/metrics`` normally for every service the alert rule
    covers: if a target is down (scrape timing out, target unreachable,
    service down) the ``rate(audit_record_failures_total[5m])`` window
    stays flat no matter how aggressively ``force_audit_failure`` runs,
    and the canary would otherwise time out after 15 minutes reporting a
    generic "did not appear" failure that points ops at Alertmanager
    when the real cause is upstream of it.

    Every job returned by :func:`_prometheus_scrape_jobs` is checked in
    a single ``up{job=~"..."}`` query. Returns ``(healthy, detail)``.
    ``healthy`` is true only when Prometheus reports ``up == 1`` for at
    least one series of EVERY configured job. Any of the following →
    unhealthy, with the detail naming the specific offending target(s):

      * ``up == 0`` for any series of a job (Prometheus tried to scrape
        and failed — wrong port, TLS error, scrape timeout, app down).
      * No ``up`` series at all for a configured job (job name typo,
        scrape config never loaded this target, Prometheus just started
        and hasn't done a discovery round yet).
      * Prometheus itself unreachable / returned a non-success
        response (without Prometheus we cannot prove anything about
        the scrape targets either way, so treat as unhealthy rather
        than silently pretending the check passed).

    If ``STAGING_PROMETHEUS_URL`` is not configured the check is
    skipped (returns healthy with a "skipped" detail) so existing
    deployments that have not yet wired up the Prometheus URL keep
    working — the worst case is the pre-check is absent and the
    canary falls back to its previous generic "did not appear"
    failure mode.
    """
    base = _prometheus_base_url()
    if not base:
        return True, "skipped: STAGING_PROMETHEUS_URL is not configured"
    jobs = _prometheus_scrape_jobs()
    selector = _scrape_job_selector(jobs)
    url = base.rstrip("/") + "/api/v1/query?" + urllib.parse.urlencode(
        {"query": selector}
    )
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return False, (
            f"Prometheus unreachable while querying {selector}: {exc!r}"
        )
    if not isinstance(payload, dict) or payload.get("status") != "success":
        return False, (
            f"Prometheus /api/v1/query for {selector} returned a "
            f"non-success response: {payload!r}"
        )
    result = ((payload.get("data") or {}).get("result")) or []
    # Bucket the returned series by their ``job`` label so we can tell
    # "this job is missing entirely" apart from "this job has a down
    # series" — they point ops at different root causes.
    down_by_job: dict[str, list[dict[str, Any]]] = {}
    up_jobs: set[str] = set()
    for series in result:
        metric = series.get("metric") or {}
        job = metric.get("job")
        value = series.get("value") or [None, None]
        # Prometheus values arrive as ``[timestamp, "1"]`` / ``[timestamp, "0"]``
        # strings; compare loosely to tolerate either form.
        if str(value[1]) == "1":
            up_jobs.add(job)
        else:
            down_by_job.setdefault(job, []).append(metric)

    missing_jobs = [job for job in jobs if job not in up_jobs and job not in down_by_job]
    # A job is unhealthy if it has any down series OR if it has no `up`
    # samples at all (down_by_job covers the former, missing the latter).
    problems: list[str] = []
    for job in missing_jobs:
        problems.append(
            f'job="{job}" (no `up` samples — the scrape target has never '
            f"been discovered or the job label is wrong)"
        )
    for job in jobs:
        down = down_by_job.get(job)
        if down:
            problems.append(
                f'job="{job}" (up=0 for {down!r} — the scrape target is '
                f"down, scrape failing or timing out)"
            )
    if problems:
        return False, (
            "Prometheus scrape target(s) unhealthy: "
            + "; ".join(problems)
            + ". audit_record_failures_total cannot rise for those "
            "service(s) no matter how many failures the canary emits."
        )
    return True, (
        f"{selector}=1 for all configured scrape target(s) "
        f"({_format_job_list(jobs)})"
    )


def _format_scrape_target_failure(spec: _CanarySpec, detail: str) -> str:
    """Specific failure message for a stalled Prometheus scrape target.

    Names the scrape target(s) explicitly so ops looks at Prometheus,
    not Alertmanager — the distinction is the whole point of the
    pre/during-emission check. ``detail`` already pinpoints which of the
    configured jobs is unhealthy; this wraps it with the canary context.
    """
    jobs = _prometheus_scrape_jobs()
    selector = _scrape_job_selector(jobs)
    return (
        f"Prometheus scrape target {selector} is not healthy: "
        f"{detail} The {spec.rate_window_seconds // 60}m rate window the "
        f"alert rule depends on cannot rise without fresh scrapes, so the "
        f"canary would otherwise time out after "
        f"{spec.appear_deadline_seconds // 60} minutes with a generic "
        f"'did not appear' message pointing at Alertmanager. Investigate "
        f"the Prometheus scrape target(s) ({_format_job_list(jobs)}) "
        f"before retrying."
    )


def _fetch_active_alerts() -> list[dict[str, Any]]:
    """Return the current Alertmanager active alerts payload.

    Uses ``/api/v2/alerts?active=true&silenced=false&inhibited=false`` so
    silenced canary runs (see README runbook note) are treated as
    "alert not active" and the assertion fails loudly rather than
    silently passing on a stale alert.
    """
    base = _alertmanager_base_url()
    if not base:
        raise RuntimeError(
            "STAGING_ALERTMANAGER_URL is not configured; the canary cannot "
            "verify the alert fired. Set it in the staging settings module."
        )
    url = base.rstrip("/") + "/api/v2/alerts?" + urllib.parse.urlencode({
        "active": "true",
        "silenced": "false",
        "inhibited": "false",
    })
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if not isinstance(payload, list):
        raise RuntimeError(f"Unexpected Alertmanager response shape: {type(payload).__name__}")
    return payload


def _match_canary_alert(
    alerts: list[dict[str, Any]], spec: _CanarySpec
) -> dict[str, Any] | None:
    for alert in alerts:
        labels = alert.get("labels") or {}
        if (
            labels.get("alertname") == spec.alert_name
            and labels.get("action") == spec.action
            and labels.get("entity_type") == spec.entity_type
        ):
            return alert
    return None


def _match_scrape_alert(
    alerts: list[dict[str, Any]], spec: "_ScrapeCanarySpec"
) -> dict[str, Any] | None:
    """Match the scrape-deadman alert by name.

    Unlike the audit canary, the scrape deadman fires on Prometheus'
    synthetic ``up`` series and carries no ``action``/``entity_type``
    label the canary controls, so it is matched on ``alertname`` alone
    (the severity assertion happens afterwards in the run body, where a
    mismatch is reported as a distinct ``bad_labels`` failure).
    """
    for alert in alerts:
        labels = alert.get("labels") or {}
        if labels.get("alertname") == spec.alert_name:
            return alert
    return None


def _post_drill_channel(spec: _CanarySpec, message: str) -> None:
    """Best-effort POST to the staging drill channel webhook.

    Slack-compatible ``{"text": ...}`` payload — works for Slack, Mattermost,
    and most generic incoming-webhook receivers. A drill channel that is not
    configured is logged loudly so the canary failure still leaves a trail in
    the worker logs.

    If the webhook IS configured but the POST itself fails (DNS error, 5xx,
    timeout, wrong URL), we additionally bump the
    ``audit_canary_webhook_failures_total`` Prometheus counter. The
    alerting stack already scrapes ``/api/v1/metrics``, so this counter
    is a secondary escalation path that survives even when the primary
    (webhook) channel is broken — a real canary failure cannot then be
    silently swallowed by a webhook outage.
    """
    webhook = _drill_webhook_url()
    if not webhook:
        logger.error(
            "Audit canary FAILED but STAGING_DRILL_WEBHOOK_URL is unset; "
            "message would have been: %s",
            message,
        )
        return
    body = json.dumps({"text": message}).encode("utf-8")
    req = urllib.request.Request(
        webhook,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        audit_canary_webhook_failures_total.labels(
            alert_name=spec.alert_name, severity=spec.severity
        ).inc()
        logger.exception(
            "Failed to post audit canary failure to drill channel "
            "(alert_name=%s, severity=%s); incremented "
            "audit_canary_webhook_failures_total so the scrape-based "
            "alerting stack still surfaces this canary failure: %s",
            spec.alert_name, spec.severity, exc,
        )


def _format_failure(spec: _CanarySpec, assertion: str) -> str:
    base = (_alertmanager_base_url() or "").rstrip("/")
    link = f"{base}/#/alerts" if base else "(STAGING_ALERTMANAGER_URL unset)"
    return (
        f":rotating_light: Audit alert canary FAILED in staging "
        f"({spec.alert_name}, severity={spec.severity}).\n"
        f"Assertion: {assertion}\n"
        f"Staging Alertmanager: {link}\n"
        f"Run the full fire drill before the next prod deploy of alert "
        f"config; log this as a 'canary failure follow-up' entry in "
        f"jump/backend/ops/drill_log.md."
    )


def _report_failure(spec: _CanarySpec, assertion: str) -> None:
    message = _format_failure(spec, assertion)
    logger.error(
        "audit-alert canary assertion failed (%s): %s", spec.alert_name, assertion
    )
    _post_drill_channel(spec, message)


def _poll_until(
    deadline_seconds: int,
    predicate,
    spec,
    *,
    poll_interval: int = _POLL_INTERVAL_SECONDS,
    early_abort=None,
    matcher=_match_canary_alert,
) -> tuple[bool, dict[str, Any] | None, str | None]:
    """Poll Alertmanager until ``predicate(matched_alert)`` is truthy or the
    deadline elapses.

    ``matched_alert`` is the canary alert dict (or ``None`` if not present).

    ``early_abort`` is an optional zero-arg callable returning either
    ``None`` (keep polling) or a string describing why polling should
    stop immediately. It is invoked once per iteration *after* the
    Alertmanager poll, so the predicate still wins if the alert showed
    up in the same iteration that the abort condition became true.

    Returns ``(success, last_matched_alert, abort_reason)``.
    ``abort_reason`` is non-None only when ``early_abort`` requested a
    stop; in that case ``success`` is False.
    """
    start = time.monotonic()
    last: dict[str, Any] | None = None
    while True:
        try:
            alerts = _fetch_active_alerts()
            last = matcher(alerts, spec)
        except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
            logger.warning("canary: Alertmanager poll failed: %s", exc)
            last = None
        if predicate(last):
            return True, last, None
        if early_abort is not None:
            reason = early_abort()
            if reason:
                return False, last, reason
        if time.monotonic() - start >= deadline_seconds:
            return False, last, None
        time.sleep(poll_interval)


def _run_canary(spec: _CanarySpec) -> str:
    """Drive ``spec``'s threshold and assert the alert fires + resolves.

    Shared body for both the warning and page nightly canaries. See the
    module docstring and ``_CanarySpec`` for why these are parameterised
    rather than duplicated.

    Returns a short status string for the Celery result backend.
    """
    # Fail fast on misconfiguration. Without these, the canary cannot
    # verify anything and would otherwise silently waste 15 minutes
    # polling a URL that does not exist, defeating its purpose.
    if not _alertmanager_base_url():
        _report_failure(
            spec,
            "STAGING_ALERTMANAGER_URL is not configured; the canary cannot "
            "verify the alert fired. Set it in the staging settings module.",
        )
        return "failed:misconfigured"

    # Pre-emission scrape-target check. If Prometheus is not scraping
    # the metrics endpoint, emitting failures is pointless — the rate
    # window stays flat and the canary would otherwise burn its full
    # appear deadline before reporting a generic "did not appear"
    # message that misdirects ops to Alertmanager. Fail fast naming
    # the scrape target instead. Skipped automatically when
    # STAGING_PROMETHEUS_URL is unset (see _check_scrape_target_health).
    healthy, detail = _check_scrape_target_health()
    if not healthy:
        _report_failure(spec, _format_scrape_target_failure(spec, detail))
        return "failed:scrape_target_down"

    logger.info(
        "audit-alert canary: starting %s; emitting %d failures at %ds intervals "
        "with action=%r entity_type=%r",
        spec.alert_name, spec.count, spec.interval_seconds,
        spec.action, spec.entity_type,
    )

    # The "alert appears" SLA is anchored to the FIRST failure, not to
    # the moment emission finishes. Emission itself can take several
    # minutes, so if we polled only after emission we would tolerate a
    # much wider window — wide enough that a real threshold-drift
    # regression (e.g. `for: 25m`) could slip past the canary. Capture
    # the anchor BEFORE emission and run emission in a background
    # thread so polling overlaps with it.
    first_failure_at = time.monotonic()
    emission_error: dict[str, BaseException] = {}

    def _emit() -> None:
        try:
            call_command(
                "force_audit_failure",
                action=spec.action,
                entity_type=spec.entity_type,
                count=spec.count,
                interval=float(spec.interval_seconds),
                i_know_this_is_not_prod=True,
            )
        except BaseException as exc:  # noqa: BLE001
            emission_error["exc"] = exc

    emitter = threading.Thread(
        target=_emit, name=f"audit-canary-emitter-{spec.severity}", daemon=True
    )
    emitter.start()

    def _remaining_appear_budget() -> int:
        elapsed = time.monotonic() - first_failure_at
        return max(0, int(spec.appear_deadline_seconds - elapsed))

    def _scrape_target_abort() -> str | None:
        # Mid-emission scrape outage: same diagnosis as the pre-emission
        # check, but caught at most one poll interval (~30s) after the
        # target falls over instead of waiting out the full appear
        # deadline. Returning a non-None reason makes _poll_until exit
        # with abort_reason set so we can swap the generic "did not
        # appear" failure for the specific scrape-target message.
        healthy_now, detail_now = _check_scrape_target_health()
        if healthy_now:
            return None
        return _format_scrape_target_failure(spec, detail_now)

    appeared, alert, abort_reason = _poll_until(
        _remaining_appear_budget(),
        predicate=lambda matched: matched is not None,
        spec=spec,
        early_abort=_scrape_target_abort,
    )

    # If emission crashed mid-flight, that itself is a canary failure —
    # we cannot trust an alert (or absence of one) when we did not
    # actually drive the threshold as documented.
    emitter.join(timeout=spec.appear_deadline_seconds)
    if "exc" in emission_error:
        _report_failure(
            spec,
            f"force_audit_failure raised before emitting all failures: "
            f"{emission_error['exc']!r}",
        )
        return "failed:force_audit_failure"

    if abort_reason and not appeared:
        # Scrape target went down mid-poll. Surface the specific
        # message (which already names the scrape target) instead of
        # the generic appear-deadline timeout — the whole point of the
        # check is to point ops at Prometheus, not Alertmanager.
        _report_failure(spec, abort_reason)
        return "failed:scrape_target_down"

    if not appeared:
        _report_failure(
            spec,
            f"{spec.alert_name} with action={spec.action!r}, "
            f"entity_type={spec.entity_type!r} did not appear in "
            f"Alertmanager within {spec.appear_deadline_seconds // 60} minutes "
            f"of the first failure.",
        )
        return "failed:not_fired"

    labels = (alert or {}).get("labels") or {}
    expected_label_values = {
        "action": spec.action,
        "entity_type": spec.entity_type,
        "severity": spec.severity,
    }
    for key, expected in expected_label_values.items():
        actual = labels.get(key)
        if actual != expected:
            _report_failure(
                spec,
                f"{spec.alert_name} fired but label {key}={actual!r} "
                f"(expected {expected!r}). Full labels: {labels!r}.",
            )
            return "failed:bad_labels"

    # The resolve SLA is anchored to the LAST failure. Emission ran for
    # ~count*interval seconds; if the emitter thread has already
    # finished, "now" is a tight upper bound on the last failure. If it
    # has not (e.g. the alert fired earlier than expected and we got
    # here mid-emission), wait it out so the rate window has something
    # to drain from.
    emitter.join(timeout=spec.count * spec.interval_seconds + 30)
    last_failure_at = time.monotonic()

    resolved, _, _ = _poll_until(
        spec.resolve_deadline_seconds,
        predicate=lambda matched: matched is None,
        spec=spec,
    )
    if not resolved:
        elapsed = int(time.monotonic() - last_failure_at)
        _report_failure(
            spec,
            f"{spec.alert_name} with action={spec.action!r} did not "
            f"resolve within {spec.resolve_deadline_seconds // 60} minutes "
            f"of the last failure ({elapsed}s elapsed). The rate window "
            f"should have drained by now; check Alertmanager and the "
            f"alert rule.",
        )
        return "failed:not_resolved"

    logger.info(
        "audit-alert canary: %s passed (fired with correct labels, resolved on schedule)",
        spec.alert_name,
    )
    return "ok"


@shared_task(name="apps.common.tasks.run_audit_alert_canary")
def run_audit_alert_canary() -> str:
    """Nightly staging canary that proves the warning audit alert still fires.

    See ``_run_canary`` and the module docstring for details. Drives
    the warning threshold via ``force_audit_failure`` with
    ``action="canary.warning"`` / ``entity_type="CanaryEntity"`` and
    asserts ``AuditRecordFailuresWarning`` appears + resolves within
    the documented windows.
    """
    return _run_canary(_WARNING_CANARY)


@shared_task(name="apps.common.tasks.run_audit_alert_page_canary")
def run_audit_alert_page_canary() -> str:
    """Nightly staging canary that proves the page audit alert still fires.

    See ``_run_canary`` and the module docstring for details. Drives
    the page threshold via ``force_audit_failure`` with
    ``action="canary.page"`` / ``entity_type="CanaryEntity"`` and
    asserts ``AuditRecordFailuresPage`` appears + resolves within the
    documented windows.

    Page-severity alerts in prod route to the on-call pager. This
    canary task uses ``action="canary.page"`` so staging Alertmanager
    routing can be configured to send the matching alert to the drill
    channel instead — that routing MUST be verified before this Beat
    entry is enabled (see ``ops/README.md`` → "Staging canary").
    """
    return _run_canary(_PAGE_CANARY)


# ── Metrics-scrape deadman canary run body ────────────────────────────────


def _check_scrape_canary_target_health(spec: _ScrapeCanarySpec) -> tuple[bool, str]:
    """Confirm the deadman's scrape target is UP before arming.

    The scrape canary deliberately drives ``up{job=spec.job}`` to 0. If
    the target is ALREADY down when the canary runs, MetricsScrapeFailing
    may already be firing (or about to) for a real reason; arming on top
    of that would both muddy a live incident and make the canary's "the
    failure I injected fired the alert" attribution meaningless. Require
    ``up == 1`` first.

    Skipped (returns healthy) when ``STAGING_PROMETHEUS_URL`` is unset,
    matching the audit canary's pre-check behaviour.
    """
    base = _prometheus_base_url()
    if not base:
        return True, "skipped: STAGING_PROMETHEUS_URL is not configured"
    selector = f'up{{job="{spec.job}"}}'
    url = base.rstrip("/") + "/api/v1/query?" + urllib.parse.urlencode(
        {"query": selector}
    )
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return False, f"Prometheus unreachable while querying {selector}: {exc!r}"
    if not isinstance(payload, dict) or payload.get("status") != "success":
        return False, (
            f"Prometheus /api/v1/query for {selector} returned a "
            f"non-success response: {payload!r}"
        )
    result = ((payload.get("data") or {}).get("result")) or []
    up = any(str((s.get("value") or [None, None])[1]) == "1" for s in result)
    if not up:
        return False, (
            f"{selector} is not up==1 (no healthy scrape sample). The "
            f"deadman target is already down; refusing to arm the canary "
            f"on top of a possibly-real scrape outage."
        )
    return True, f"{selector}=1"


def _format_scrape_canary_failure(spec: _ScrapeCanarySpec, assertion: str) -> str:
    base = (_alertmanager_base_url() or "").rstrip("/")
    link = f"{base}/#/alerts" if base else "(STAGING_ALERTMANAGER_URL unset)"
    return (
        f":rotating_light: Metrics-scrape deadman canary FAILED in staging "
        f"({spec.alert_name}, severity={spec.severity}).\n"
        f"Assertion: {assertion}\n"
        f"Staging Alertmanager: {link}\n"
        f"This canary deliberately fails the staging /api/v1/metrics scrape "
        f"to prove {spec.alert_name} still fires; a failure here means the "
        f"scrape deadman may NOT fire on a real scraper outage and on-call "
        f"could go blind silently. Run the metrics-scraper drill and log a "
        f"'canary failure follow-up' entry in jump/backend/ops/drill_log.md."
    )


def _report_scrape_canary_failure(spec: _ScrapeCanarySpec, assertion: str) -> None:
    logger.error(
        "metrics-scrape canary assertion failed (%s): %s",
        spec.alert_name, assertion,
    )
    _post_drill_channel(spec, _format_scrape_canary_failure(spec, assertion))


def _run_metrics_scrape_canary(spec: _ScrapeCanarySpec) -> str:
    """Drive a staging scrape failure and assert the deadman fires + resolves.

    Returns a short status string for the Celery result backend.
    """
    # Fail fast on misconfiguration — without Alertmanager we cannot
    # verify anything and would waste the whole appear budget.
    if not _alertmanager_base_url():
        _report_scrape_canary_failure(
            spec,
            "STAGING_ALERTMANAGER_URL is not configured; the canary cannot "
            "verify the alert fired. Set it in the staging settings module.",
        )
        return "failed:misconfigured"

    # The injection lever (MetricsView returning 404 while the cache flag
    # is armed) only works when METRICS_SCRAPE_CANARY_ENABLED is set in
    # the staging overlay. Without it, arming sets a flag MetricsView
    # ignores, the scrape never fails, and the canary would burn its
    # whole appear budget for nothing. Fail fast and loud instead.
    if not getattr(settings, "METRICS_SCRAPE_CANARY_ENABLED", False):
        _report_scrape_canary_failure(
            spec,
            "METRICS_SCRAPE_CANARY_ENABLED is not set, so MetricsView will "
            "ignore the failure-injection flag and the scrape can never be "
            "driven down. Enable it in the staging settings overlay before "
            "scheduling this canary (it is intentionally off in prod).",
        )
        return "failed:disabled"

    # Pre-arm health check: the target must currently be UP, otherwise a
    # real scrape outage is already in progress and arming would corrupt
    # the attribution. Skipped when STAGING_PROMETHEUS_URL is unset.
    healthy, detail = _check_scrape_canary_target_health(spec)
    if not healthy:
        _report_scrape_canary_failure(
            spec, f"Pre-arm scrape-health check failed: {detail}"
        )
        return "failed:scrape_target_down"

    logger.info(
        "metrics-scrape canary: arming failure injection for %s "
        "(job=%s) for up to %ds; appear deadline ~%dm",
        spec.alert_name, spec.job, spec.arm_ttl_seconds,
        spec.appear_deadline_seconds // 60,
    )

    # Arm the failure injection. The appear SLA is anchored here: the
    # last good scrape was just before this point, so the alert can only
    # fire once that sample ages out of the rule's lookback window.
    arm_scrape_failure(spec.arm_ttl_seconds)
    try:
        appeared, alert, _ = _poll_until(
            spec.appear_deadline_seconds,
            predicate=lambda matched: matched is not None,
            spec=spec,
            matcher=_match_scrape_alert,
        )
        if not appeared:
            _report_scrape_canary_failure(
                spec,
                f"{spec.alert_name} did not appear in Alertmanager within "
                f"{spec.appear_deadline_seconds // 60} minutes of arming the "
                f"scrape failure (job={spec.job!r}). The scrape deadman may "
                f"not fire on a real scraper outage.",
            )
            return "failed:not_fired"

        labels = (alert or {}).get("labels") or {}
        actual_severity = labels.get("severity")
        if actual_severity != spec.severity:
            _report_scrape_canary_failure(
                spec,
                f"{spec.alert_name} fired but label severity="
                f"{actual_severity!r} (expected {spec.severity!r}). A "
                f"severity drift changes which channel the deadman routes "
                f"to. Full labels: {labels!r}.",
            )
            return "failed:bad_labels"
    finally:
        # Always restore the scrape, even on assertion failure or an
        # exception, so a failed run can never leave staging
        # /api/v1/metrics 404ing past this task. The armed TTL is only a
        # backstop for a hard crash that skips this.
        disarm_scrape_failure()

    # Resolve SLA is anchored to the moment the scrape was restored.
    last_failure_at = time.monotonic()
    resolved, _, _ = _poll_until(
        spec.resolve_deadline_seconds,
        predicate=lambda matched: matched is None,
        spec=spec,
        matcher=_match_scrape_alert,
    )
    if not resolved:
        elapsed = int(time.monotonic() - last_failure_at)
        _report_scrape_canary_failure(
            spec,
            f"{spec.alert_name} did not resolve within "
            f"{spec.resolve_deadline_seconds // 60} minutes of restoring the "
            f"scrape ({elapsed}s elapsed). The next successful scrape should "
            f"have cleared it; check Alertmanager and the scrape target.",
        )
        return "failed:not_resolved"

    logger.info(
        "metrics-scrape canary: %s passed (fired with correct severity, "
        "resolved after the scrape was restored)",
        spec.alert_name,
    )
    return "ok"


@shared_task(name="apps.common.tasks.run_metrics_scrape_canary")
def run_metrics_scrape_canary() -> str:
    """Nightly staging canary proving the metrics-scrape deadman still fires.

    The audit canaries prove the *audit-emission* alerts fire; this one
    proves the *scrape deadman* (``MetricsScrapeFailing``) fires — i.e.
    that "the scraper itself broke" is loud rather than silently rendering
    every audit alert as "no data".

    It deliberately fails the staging ``/api/v1/metrics`` scrape for ~15
    minutes (via the staging-only failure injection in
    ``apps/common/scrape_canary.py`` + ``MetricsView``), asserts
    ``MetricsScrapeFailing`` appears in Alertmanager within the rule's
    lookback window + headroom, restores the scrape, and asserts the
    alert resolves. ``MetricsScrapeFailing`` is severity=warning, which
    routes to the staging drill channel, NOT the on-call pager — see
    ``ops/README.md`` → "Metrics-scrape deadman canary".
    """
    return _run_metrics_scrape_canary(_METRICS_SCRAPE_CANARY)


# ── Page-canary routing regression check ──────────────────────────────────
# The canary task above (run_audit_alert_page_canary) deliberately fires
# a severity="page" alert at 04:17 UTC. Routing for that alert to the
# drill channel is verified once, by hand, when the Beat entry is first
# enabled. The task below catches the FOLLOWING failure mode:
#
#   * Staging Alertmanager routing was correct on day 1.
#   * A later route refactor drops or reorders the action=~"canary\..*"
#     carve-out.
#   * The next nightly run pages the real on-call rotation at 04:17 UTC.
#
# It runs separately from the canary itself — clearly distinct from
# run_audit_alert_page_canary — so a regression is still caught even if
# the canary's Beat entry has been paused for maintenance (see README →
# "Silencing the canary for planned staging Alertmanager downtime").
# Scheduled well before 04:17 UTC so a failure surfaces in the drill
# channel before the canary would actually page.


def _fetch_alertmanager_config_yaml() -> str:
    """Fetch the staging Alertmanager's currently-loaded config.

    Alertmanager exposes the loaded config as a YAML string at
    ``/api/v2/status`` under ``config.original``. Pulling it at check
    time (rather than reading a checked-in file) guarantees we are
    asserting against what staging is *actually running* — not against
    a repo snapshot that may be ahead of or behind the deployed
    config.
    """
    base = _alertmanager_base_url()
    if not base:
        raise RuntimeError(
            "STAGING_ALERTMANAGER_URL is not configured; the page-canary "
            "routing check cannot reach Alertmanager."
        )
    url = base.rstrip("/") + "/api/v2/status"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    config_block = payload.get("config") or {}
    original = config_block.get("original")
    if not isinstance(original, str) or not original.strip():
        raise RuntimeError(
            "Alertmanager /api/v2/status did not include config.original; "
            "cannot resolve routing without the loaded config."
        )
    return original


def _expected_drill_receiver() -> str | None:
    return getattr(settings, "STAGING_DRILL_RECEIVER", None)


def _post_canary_routing_failure(
    *,
    spec: _CanarySpec,
    labels: Mapping[str, str],
    detail: str,
    dispatches: list[Dispatch] | None,
    deadline_note: str,
) -> None:
    """Post a routing-check failure to the drill channel.

    Parameterised over the canary spec / labels so the warning- and
    page-canary checks share one rendering path. The message names the
    canary action label and the AM config endpoint (``/api/v2/status``
    is where ``config.original`` comes from), not Alertmanager
    generally, so the on-call reader can locate the carve-out without
    grepping.

    ``dispatches`` semantics:

    - ``None`` — the check failed before routing was simulated
      (misconfig, fetch error, parse error).
    - empty list — routing simulated to no receivers at all (either
      malformed config, or an inhibit rule short-circuited the check
      before dispatch was computed). The detail string distinguishes
      the two so the drill-channel reader can tell them apart.
    - non-empty — at least one dispatch; each carries its matched-
      route path so on-call can jump straight to the offending route.
    """
    base = (_alertmanager_base_url() or "").rstrip("/")
    link = f"{base}/#/status" if base else "(STAGING_ALERTMANAGER_URL unset)"
    action_label = labels.get("action", "(missing action label)")
    if dispatches is None:
        receiver_summary = "(unresolved)"
        path_summary = "(unresolved — routing was not simulated)"
    elif not dispatches:
        receiver_summary = "[]"
        path_summary = "(no receivers — see Detail for cause)"
    else:
        receiver_summary = repr([d.receiver for d in dispatches])
        path_summary = "\n  " + "\n  ".join(
            d.render_path() for d in dispatches
        )
    message = (
        f":rotating_light: Canary ROUTING regression in staging "
        f"Alertmanager for action={action_label!r}.\n"
        f"Alert labels checked: {dict(labels)!r}\n"
        f"Resolved receivers: {receiver_summary}\n"
        f"Matched route(s):"
        f"{path_summary if path_summary.startswith(chr(10)) else ' ' + path_summary}\n"
        f"Detail: {detail}\n"
        f"Staging Alertmanager config (config.original at "
        f"/api/v2/status): {link}\n"
        f"{deadline_note} See ops/README.md → 'Staging canary' → "
        f"'Routing verification'."
    )
    # Log the matched path alongside the detail so the structured log
    # line is sufficient to locate the offending route without
    # cross-referencing the drill-channel message.
    logger.error(
        "%s routing check failed: %s; matched routes: %s",
        action_label, detail,
        path_summary.strip() if dispatches else path_summary,
    )
    # Reuse the canary's own spec so a webhook outage during the
    # routing check bumps audit_canary_webhook_failures_total with the
    # same (alert_name, severity) labels as a real canary failure
    # — the scrape-based escalation path stays consistent across both
    # surfaces of "this canary cannot reach the drill channel".
    _post_drill_channel(spec, message)


def _run_canary_routing_check(
    *,
    spec: _CanarySpec,
    labels: Mapping[str, str],
    deadline_note: str,
    misconfigured_detail: str,
) -> str:
    """Shared body of the page- and warning-canary routing tasks.

    Fails closed on every step (missing setting, fetch error, parse
    error, simulator rejection, wrong receiver, target of an inhibit
    rule). Every failure posts to the drill channel via
    :func:`_post_canary_routing_failure`, so the failure message names
    the canary action label and the AM ``/api/v2/status`` endpoint
    rather than reporting "Alertmanager broke" with no breadcrumb.
    """

    def _fail(detail: str, dispatches: list[Dispatch] | None) -> None:
        _post_canary_routing_failure(
            spec=spec,
            labels=labels,
            detail=detail,
            dispatches=dispatches,
            deadline_note=deadline_note,
        )

    expected = _expected_drill_receiver()
    if not expected:
        _fail(misconfigured_detail, dispatches=None)
        return "failed:misconfigured"

    try:
        raw_yaml = _fetch_alertmanager_config_yaml()
    except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
        _fail(
            f"Could not fetch Alertmanager config from /api/v2/status: "
            f"{exc!r}. Routing cannot be verified; treat as a regression "
            f"until proven otherwise.",
            dispatches=None,
        )
        return "failed:fetch"

    try:
        # Use the line-preserving loader so the matched-route path in
        # any failure message can point at the offending route's source
        # line, not just its index — see load_config_with_lines.
        config = load_config_with_lines(raw_yaml)
    except yaml.YAMLError as exc:
        _fail(
            f"Alertmanager config.original is not valid YAML: {exc!r}.",
            dispatches=None,
        )
        return "failed:parse"

    if not isinstance(config, dict):
        _fail(
            f"Alertmanager config.original parsed to a "
            f"{type(config).__name__}, not a mapping; cannot resolve routing.",
            dispatches=None,
        )
        return "failed:parse"

    try:
        ok, dispatches, detail = check_canary_routing(
            config,
            labels=labels,
            action_label=labels["action"],
            expected_receiver=expected,
        )
    except ValueError as exc:
        # ``exc`` already carries the offending route's location (index
        # + source line, when available) — see _dispatch /
        # resolve_dispatch in alertmanager_routing. Quote with ``{exc}``
        # rather than ``{exc!r}`` so the location reads cleanly in the
        # drill-channel post instead of being buried inside a
        # ``ValueError(...)`` repr wrapper.
        _fail(
            f"Alertmanager config rejected by routing simulator: {exc}",
            dispatches=None,
        )
        return "failed:simulator"

    if not ok:
        _fail(detail, dispatches)
        # Inhibit-rule regressions and wrong-receiver regressions are
        # distinct failure modes; the dispatcher tags them so Beat /
        # task-result dashboards can distinguish "the canary would be
        # silenced" from "the canary would page on-call".
        if "inhibit_rules" in detail:
            return "failed:inhibited"
        return "failed:wrong_receiver"

    logger.info(
        "%s routing check passed: receivers=%r expected=%r",
        labels["action"], [d.receiver for d in dispatches], expected,
    )
    # Heartbeat: stamp last-success so the routing-check liveness
    # watchdog (``check_canary_routing_check_heartbeat``) can tell
    # the difference between "ran and passed" and "did not run at
    # all" — the latter being the silent-failure mode this stamp
    # exists to expose. Only recorded on the "ok" return; every
    # other return path is a routing failure that has already been
    # posted to the drill channel by ``_fail``, and stamping those
    # would let a failing check masquerade as a live one.
    _record_routing_check_success(labels["action"])
    return "ok"


@shared_task(name="apps.common.tasks.check_audit_page_canary_routing")
def check_audit_page_canary_routing() -> str:
    """Resolve staging Alertmanager routing for the page-canary labels.

    Fails loudly to the drill channel if the dispatched receiver is
    anything other than the configured ``STAGING_DRILL_RECEIVER`` —
    i.e. if a route refactor has dropped or reordered the
    ``action=~"canary\\..*"`` carve-out and the next nightly page
    canary would land on the real on-call pager. Also flags inhibit
    rules whose target matchers would silence the page canary, which
    would otherwise look like a "did not appear" pipeline bug.

    Designed to run on its own Beat schedule a few hours before the
    page canary's 04:17 UTC run, so the regression surfaces in the
    drill channel BEFORE anyone gets woken up. Also runnable ad-hoc
    via ``celery -A jump call
    apps.common.tasks.check_audit_page_canary_routing``.
    """
    return _run_canary_routing_check(
        spec=_PAGE_CANARY,
        labels=PAGE_CANARY_ALERT_LABELS,
        deadline_note=(
            "Fix routing BEFORE 04:17 UTC or the nightly page canary will "
            "wake the real on-call rotation."
        ),
        misconfigured_detail=(
            "STAGING_DRILL_RECEIVER is not configured; the routing check "
            "cannot assert which receiver the page canary should land in. "
            "Set it in the staging settings module to the Alertmanager "
            "receiver name of the drill-channel webhook."
        ),
    )


# ── Staging Alertmanager uptime probe ─────────────────────────────────────
# The two nightly canaries and the routing check all assume the staging
# Alertmanager is reachable on the schedule they run. If staging
# Alertmanager itself goes silent for days (network change, cert expiry,
# upgrade gone wrong) all three of them fail closed to the drill channel
# with their own messages — which is correct, but indistinguishable from
# a real alert-rule / routing regression and produces up to three
# duplicated drill-channel posts per night for a single root cause.
#
# This probe runs on a much shorter cadence than any of those tasks,
# tracks consecutive failures in the shared Django cache (so the streak
# survives Celery worker restarts), and only posts a distinct
# "Alertmanager dependency unavailable" message to the drill channel
# after STAGING_ALERTMANAGER_PROBE_FAILURE_THRESHOLD consecutive
# failures. Subsequent re-posts are throttled to once per threshold of
# additional consecutive failures, so a multi-day outage produces a
# steady low-volume signal instead of a per-run flood.
#
# Independent of the canaries and the routing check on purpose: a single
# Alertmanager outage should produce ONE escalation surface here, plus
# whatever the canaries surface on their own much slower cadence.

_PROBE_FAILURE_STREAK_CACHE_KEY = "staging_alertmanager_probe:consecutive_failures"
# Cache TTL: long enough that a streak survives across the probe cadence
# even under cache pressure, but short enough that a forgotten/abandoned
# streak (e.g. probe Beat entry removed) eventually clears on its own.
_PROBE_STREAK_TTL_SECONDS = 7 * 24 * 60 * 60


def _probe_failure_threshold() -> int:
    """Consecutive-failure count before the probe posts to the drill channel.

    Configurable via ``STAGING_ALERTMANAGER_PROBE_FAILURE_THRESHOLD``
    in the staging settings module. Defaults to 3 so that a probe run
    every 15 minutes only escalates after ~45 minutes of sustained
    unavailability — well below the canary cadences (hours) and well
    above transient network blips (single-run timeouts).
    """
    raw = getattr(settings, "STAGING_ALERTMANAGER_PROBE_FAILURE_THRESHOLD", 3)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 3
    return max(1, value)


# Default probe cadence in seconds. Must mirror the Beat schedule for
# ``probe_staging_alertmanager`` in ``jump/settings_staging.py``
# (``crontab(minute="*/15")`` → 900s). Only used to translate a failure
# streak count into a human-readable "was down for ~X" estimate on the
# recovery post — the probe's escalation logic itself never depends on it.
_PROBE_CADENCE_SECONDS_DEFAULT = 15 * 60


def _probe_cadence_seconds() -> int:
    """Probe cadence in seconds, used to estimate outage length on recovery.

    The recovery post reports how long Alertmanager was unreachable as
    ``streak × cadence``. The cadence lives in the Beat schedule, not in
    code, so it is exposed here (overridable via
    ``STAGING_ALERTMANAGER_PROBE_CADENCE_SECONDS``) to keep the estimate
    accurate if a deployment retunes the schedule — a wrong cadence only
    skews the cosmetic duration text, never whether the probe escalates.
    """
    raw = getattr(
        settings,
        "STAGING_ALERTMANAGER_PROBE_CADENCE_SECONDS",
        _PROBE_CADENCE_SECONDS_DEFAULT,
    )
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = _PROBE_CADENCE_SECONDS_DEFAULT
    return max(1, value)


def _format_outage_duration(seconds: int) -> str:
    """Render an outage length as a compact ``~N minutes`` / ``~N.N hours``.

    Used only for the recovery post's human-readable summary, so an
    approximate value is fine — the point is for on-call to gauge
    severity at a glance, not for precise accounting.
    """
    minutes = seconds // 60
    if minutes < 60:
        return f"~{minutes} minutes"
    hours = minutes / 60
    return f"~{hours:.1f} hours"


def _probe_alertmanager_status() -> None:
    """Probe Alertmanager's /api/v2/status. Raises on any failure.

    A successful probe is defined as a 2xx response with a JSON body
    that includes a ``config`` block — same shape the routing check
    already relies on. Anything else (network error, non-2xx, non-JSON,
    missing ``config``) is treated as "dependency unavailable" so a
    half-up Alertmanager (responding but not serving config) is not
    silently treated as healthy.
    """
    base = _alertmanager_base_url()
    if not base:
        raise RuntimeError(
            "STAGING_ALERTMANAGER_URL is not configured; the uptime probe "
            "cannot reach Alertmanager."
        )
    url = base.rstrip("/") + "/api/v2/status"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if not isinstance(payload, dict) or "config" not in payload:
        raise RuntimeError(
            "Alertmanager /api/v2/status response missing 'config' block; "
            "treating as unavailable."
        )


def _post_probe_failure(streak: int, threshold: int, last_error: str) -> None:
    """POST the distinct "Alertmanager dependency unavailable" message.

    Deliberately worded differently from the canary / routing-check
    failure messages so an on-call lead skimming the drill channel can
    tell at a glance which of "Alertmanager is down" vs. "Alertmanager
    is up but routing regressed" vs. "rule fired late" is happening.

    Bumps ``staging_alertmanager_probe_webhook_failures_total`` on
    webhook delivery error so a correlated "Alertmanager down AND drill
    webhook broken" outage still leaves a Prometheus-scraped trail.
    """
    base = (_alertmanager_base_url() or "").rstrip("/")
    link = f"{base}/#/status" if base else "(STAGING_ALERTMANAGER_URL unset)"
    message = (
        f":warning: Staging Alertmanager dependency UNAVAILABLE "
        f"(GET /api/v2/status failed {streak} consecutive probes, "
        f"threshold={threshold}).\n"
        f"Last error: {last_error}\n"
        f"Staging Alertmanager: {link}\n"
        f"This is NOT a canary / routing regression — the probe could not "
        f"reach Alertmanager at all. Any 'canary did not appear' or "
        f"'routing check failed:fetch' drill-channel posts during this "
        f"window are downstream of the same outage. Investigate network "
        f"/ cert / upgrade state before re-enabling the canaries' Beat "
        f"entries. See ops/README.md → 'Staging Alertmanager uptime probe'."
    )
    logger.error(
        "staging Alertmanager probe FAILED %d consecutive times "
        "(threshold=%d): %s", streak, threshold, last_error,
    )
    _deliver_probe_drill_post(message, kind="failure")


def _post_probe_recovery(streak: int, threshold: int) -> None:
    """POST the distinct "Alertmanager dependency RECOVERED" message.

    Sent on the first successful probe after a failure streak that had
    already crossed ``threshold`` (so a single transient blip still
    recovers silently). Worded distinctly from BOTH the
    dependency-unavailable post and the canary-success message so a
    drill-channel skim makes the down→up transition obvious and closes
    the loop on the earlier outage post without ops having to infer
    recovery from the absence of new failure posts.

    Reuses the same webhook-delivery path as the failure post, so a
    correlated "Alertmanager recovered BUT drill webhook still broken"
    window still bumps the Prometheus counter scrape-based alerting can
    see.
    """
    cadence = _probe_cadence_seconds()
    duration = _format_outage_duration(streak * cadence)
    base = (_alertmanager_base_url() or "").rstrip("/")
    link = f"{base}/#/status" if base else "(STAGING_ALERTMANAGER_URL unset)"
    message = (
        f":white_check_mark: Staging Alertmanager dependency RECOVERED "
        f"(was down for {duration}).\n"
        f"GET /api/v2/status is reachable again and serving config after "
        f"{streak} consecutive failed probes (threshold={threshold}, "
        f"~{cadence // 60}m cadence).\n"
        f"Staging Alertmanager: {link}\n"
        f"This closes the earlier 'dependency UNAVAILABLE' post — it is NOT "
        f"a canary success or a routing-check result. Re-enable any canary "
        f"Beat entries paused during the outage. See ops/README.md → "
        f"'Staging Alertmanager uptime probe'."
    )
    logger.warning(
        "staging Alertmanager probe RECOVERED after %d consecutive failures "
        "(threshold=%d, outage %s)", streak, threshold, duration,
    )
    _deliver_probe_drill_post(message, kind="recovery")


def _deliver_probe_drill_post(message: str, *, kind: str) -> None:
    """Best-effort POST of a probe message to the drill channel webhook.

    Shared by the failure and recovery posts. On webhook delivery error
    bumps ``staging_alertmanager_probe_webhook_failures_total`` so a
    broken webhook still leaves a Prometheus-scraped trail. An unset
    webhook is logged loudly rather than silently swallowed.
    """
    webhook = _drill_webhook_url()
    if not webhook:
        logger.error(
            "Staging Alertmanager probe %s message could not be delivered; "
            "STAGING_DRILL_WEBHOOK_URL is unset. Message would have been: %s",
            kind, message,
        )
        return
    body = json.dumps({"text": message}).encode("utf-8")
    req = urllib.request.Request(
        webhook,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        staging_alertmanager_probe_webhook_failures_total.inc()
        logger.exception(
            "Failed to post staging Alertmanager probe %s to drill channel; "
            "incremented staging_alertmanager_probe_webhook_failures_total "
            "so the scrape-based alerting stack still surfaces this: %s",
            kind, exc,
        )


@shared_task(name="apps.common.tasks.probe_staging_alertmanager")
def probe_staging_alertmanager() -> str:
    """Probe staging Alertmanager and escalate after sustained outages.

    Runs on a short cadence (see Beat schedule in
    ``jump/settings_staging.py``). Tracks consecutive failures in the
    Django cache so the streak survives Celery worker restarts. Posts
    a distinct dependency-unavailable message to the drill channel
    only after ``STAGING_ALERTMANAGER_PROBE_FAILURE_THRESHOLD``
    consecutive failures, then re-posts every additional threshold-
    worth of consecutive failures so a multi-day outage produces a
    steady low-volume signal rather than a per-run flood.

    On any successful probe the streak resets to zero.
    """
    threshold = _probe_failure_threshold()
    try:
        _probe_alertmanager_status()
    except (urllib.error.URLError, TimeoutError, RuntimeError, ValueError) as exc:
        # ``cache.incr`` requires the key to already exist; seed it on
        # the first failure of a streak.
        try:
            streak = cache.incr(_PROBE_FAILURE_STREAK_CACHE_KEY)
        except ValueError:
            streak = 1
            cache.set(
                _PROBE_FAILURE_STREAK_CACHE_KEY,
                streak,
                _PROBE_STREAK_TTL_SECONDS,
            )
        logger.warning(
            "staging Alertmanager probe failed (streak=%d, threshold=%d): %s",
            streak, threshold, exc,
        )
        # Post when first crossing the threshold, then once every
        # ``threshold`` consecutive failures after that. With cadence=15m
        # and threshold=3 that is one post at ~45m of outage, then
        # another at ~90m, ~135m, etc. — bounded volume regardless of
        # how long Alertmanager stays down.
        if streak >= threshold and streak % threshold == 0:
            _post_probe_failure(streak, threshold, repr(exc))
            return f"failed:posted:streak={streak}"
        return f"failed:streak={streak}"

    # Read the streak BEFORE clearing it: a success that ends a streak
    # which had already crossed the threshold must close the loop on the
    # earlier "dependency UNAVAILABLE" post with a distinct "RECOVERED"
    # message. A streak that never crossed the threshold (single transient
    # blip that never posted) recovers silently — no on-call noise.
    prior = cache.get(_PROBE_FAILURE_STREAK_CACHE_KEY)
    cache.delete(_PROBE_FAILURE_STREAK_CACHE_KEY)
    try:
        prior_streak = int(prior) if prior is not None else 0
    except (TypeError, ValueError):
        prior_streak = 0
    if prior_streak >= threshold:
        _post_probe_recovery(prior_streak, threshold)
        logger.info(
            "staging Alertmanager probe ok (recovered after streak=%d)",
            prior_streak,
        )
        return f"ok:recovered:streak={prior_streak}"
    logger.info("staging Alertmanager probe ok (streak reset)")
    return "ok"


# ── Staging Prometheus uptime probe ───────────────────────────────────────
# The nightly canary's ``_check_scrape_target_health`` pre-check proves
# Prometheus is *scraping the metrics endpoint* — but it only runs at the
# canary cadence (nightly). If staging Prometheus itself (the server, not
# the scrape target) goes down between canary runs, nothing notices until
# the next 03:17 / 04:17 UTC run, up to 24 hours later. Meanwhile the
# whole scrape-based escalation stack is blind: every counter the rules
# depend on (audit_record_failures_total, the *_webhook_failures_total
# fallbacks, the watchdog liveness counter) stops being collected, so a
# dead Prometheus silences ALL of them at once.
#
# This probe mirrors ``probe_staging_alertmanager`` exactly — short Beat
# cadence, consecutive-failure streak in the shared Django cache (so it
# survives worker restarts), escalate-after-threshold with bounded
# re-posting — but points at Prometheus' ``/-/healthy`` liveness endpoint
# and posts a Prometheus-specific message so on-call can tell "Prometheus
# is down" apart from "Alertmanager is down" / "rule fired late" /
# "routing regressed".
#
# Independent of the Alertmanager probe and the canaries on purpose: a
# dead Prometheus and a dead Alertmanager are distinct outages with
# distinct fixes, and conflating them is exactly the ambiguity these
# dedicated probes exist to remove.

_PROMETHEUS_PROBE_FAILURE_STREAK_CACHE_KEY = (
    "staging_prometheus_probe:consecutive_failures"
)
# Same TTL rationale as the Alertmanager probe streak: long enough that a
# streak survives the probe cadence under cache pressure, short enough
# that an abandoned streak (Beat entry removed) eventually clears itself.
_PROMETHEUS_PROBE_STREAK_TTL_SECONDS = 7 * 24 * 60 * 60


def _prometheus_probe_failure_threshold() -> int:
    """Consecutive-failure count before the Prometheus probe escalates.

    Configurable via ``STAGING_PROMETHEUS_PROBE_FAILURE_THRESHOLD`` in
    the staging settings module. Defaults to 3 so that a probe run every
    5 minutes only escalates after ~15 minutes of sustained
    unavailability — within minutes of a real outage (the whole point of
    this probe vs. the up-to-24h canary gap) while still riding out a
    single-run network blip.
    """
    raw = getattr(settings, "STAGING_PROMETHEUS_PROBE_FAILURE_THRESHOLD", 3)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 3
    return max(1, value)


# Default Prometheus probe cadence in seconds. Must mirror the Beat
# schedule for ``probe_staging_prometheus`` in ``jump/settings_staging.py``
# (``crontab(minute="*/5")`` → 300s). Only used to translate a failure
# streak count into a human-readable "was down for ~X" estimate on the
# recovery post — the probe's escalation logic itself never depends on it.
_PROMETHEUS_PROBE_CADENCE_SECONDS_DEFAULT = 5 * 60


def _prometheus_probe_cadence_seconds() -> int:
    """Prometheus probe cadence in seconds, used to estimate outage length.

    The recovery post reports how long Prometheus was unreachable as
    ``streak × cadence``. The cadence lives in the Beat schedule, not in
    code, so it is exposed here (overridable via
    ``STAGING_PROMETHEUS_PROBE_CADENCE_SECONDS``) to keep the estimate
    accurate if a deployment retunes the schedule — a wrong cadence only
    skews the cosmetic duration text, never whether the probe escalates.
    """
    raw = getattr(
        settings,
        "STAGING_PROMETHEUS_PROBE_CADENCE_SECONDS",
        _PROMETHEUS_PROBE_CADENCE_SECONDS_DEFAULT,
    )
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = _PROMETHEUS_PROBE_CADENCE_SECONDS_DEFAULT
    return max(1, value)


def _http_get_prometheus(url: str) -> bytes:
    """GET a Prometheus URL and return the raw body. Raises on failure.

    ``urllib`` raises ``urllib.error.HTTPError`` (a ``URLError``
    subclass) for non-2xx responses, so a 503 surfaces as a failure
    here rather than being mistaken for success.
    """
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.read()


def _probe_prometheus_health() -> None:
    """Probe staging Prometheus liveness, readiness, and query engine.

    Raises on any failure. Three escalating checks run in order, each
    naming a DISTINCT symptom so the drill-channel escalation points
    ops at the actual problem rather than a generic "unreachable":

    1. ``GET /-/healthy`` — the Prometheus *process* is alive enough to
       serve HTTP. A network error / non-2xx here means Prometheus is
       unreachable or crashed. (vs. the canary's
       ``_check_scrape_target_health``, which queries ``up{job=...}`` to
       prove the metrics *target* is being scraped — a different thing.)
    2. ``GET /-/ready`` — Prometheus is ready to serve traffic. A
       failure here while ``/-/healthy`` passes means Prometheus is up
       but NOT READY — typically replaying its WAL or doing a long
       compaction — during which rule evaluation is suspended, so the
       alerting stack is just as blind as if the process were down.
    3. ``GET /api/v1/query?query=vector(1)`` returning a success status
       — the query engine / TSDB can actually answer queries. A
       Prometheus that passes both health endpoints but errors on a
       trivial query (wedged TSDB, corrupt block) evaluates no rules
       either, so this half-up state must escalate too.

    The readiness and query failures are wrapped in ``RuntimeError``
    with a symptom string so the escalation message names the specific
    failure mode; a bare liveness failure is left to propagate
    unwrapped because its own ``URLError`` already reads as
    "unreachable / crashed".
    """
    base = _prometheus_base_url()
    if not base:
        raise RuntimeError(
            "STAGING_PROMETHEUS_URL is not configured; the uptime probe "
            "cannot reach Prometheus."
        )
    base = base.rstrip("/")

    # 1. Liveness. A bare URLError/HTTPError here already reads as
    # "unreachable / crashed"; let it propagate unwrapped.
    _http_get_prometheus(base + "/-/healthy")

    # 2. Readiness. Translate a failure into an explicit "up but not
    # ready" symptom — the most common half-up state and the one most
    # likely to be misread as healthy.
    try:
        _http_get_prometheus(base + "/-/ready")
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(
            f"Prometheus is alive (/-/healthy OK) but NOT READY "
            f"(/-/ready failed: {exc!r}); it is likely replaying its WAL "
            f"or compacting, during which rule evaluation is suspended — "
            f"the alerting stack is blind even though the process is up."
        ) from exc

    # 3. Query engine / TSDB. Prove Prometheus can answer a trivial
    # query; a wedged TSDB passes both health endpoints but evaluates
    # no rules.
    query_url = base + "/api/v1/query?" + urllib.parse.urlencode(
        {"query": "vector(1)"}
    )
    try:
        raw = _http_get_prometheus(query_url)
        payload = json.loads(raw.decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise RuntimeError(
            f"Prometheus is alive and ready but its QUERY ENGINE is not "
            f"answering (GET /api/v1/query?query=vector(1) failed: "
            f"{exc!r}); a wedged TSDB / corrupt block evaluates no alert "
            f"rules even though both health endpoints pass."
        ) from exc
    if not isinstance(payload, dict) or payload.get("status") != "success":
        raise RuntimeError(
            f"Prometheus query engine returned a non-success response to "
            f"vector(1): {payload!r}; the TSDB / query path is unhealthy "
            f"so rule evaluation cannot be trusted."
        )


def _post_prometheus_probe_failure(
    streak: int, threshold: int, last_error: str
) -> None:
    """POST the distinct "Prometheus dependency unavailable" message.

    Deliberately worded differently from the Alertmanager-probe, canary,
    and routing-check messages so an on-call lead skimming the drill
    channel can tell at a glance that *Prometheus itself* is down — a
    distinct failure mode that silences the entire scrape-based
    escalation stack (every counter the rules depend on stops being
    collected) rather than just one alert path.

    Bumps ``staging_prometheus_probe_webhook_failures_total`` on webhook
    delivery error so a correlated "Prometheus down AND drill webhook
    broken" outage still leaves a breadcrumb a remote-write / federated
    long-term store can see.
    """
    base = (_prometheus_base_url() or "").rstrip("/")
    link = base if base else "(STAGING_PROMETHEUS_URL unset)"
    message = (
        f":rotating_light: Staging Prometheus dependency UNAVAILABLE "
        f"(liveness/readiness/query probe failed {streak} consecutive "
        f"probes, threshold={threshold}).\n"
        f"Last error: {last_error}\n"
        f"Staging Prometheus: {link}\n"
        f"This is NOT a canary / routing / Alertmanager regression — the "
        f"probe found PROMETHEUS itself unhealthy (unreachable, up but "
        f"not ready, or unable to answer queries — see 'Last error' "
        f"above for which). In any of those states the entire "
        f"scrape-based escalation stack is blind: audit_record_failures_total "
        f"and the *_webhook_failures_total fallback counters stop being "
        f"collected and no alert rules evaluate, so a real audit-alert "
        f"or canary regression during this window will NOT page. The "
        f"nightly canary's own 'scrape target down' pre-check would not "
        f"catch this until its next 03:17/04:17 UTC run. Investigate "
        f"network / cert / process / TSDB state of staging Prometheus "
        f"now. See ops/README.md → 'Staging Prometheus uptime probe'."
    )
    logger.error(
        "staging Prometheus probe FAILED %d consecutive times "
        "(threshold=%d): %s", streak, threshold, last_error,
    )
    webhook = _drill_webhook_url()
    if not webhook:
        logger.error(
            "Staging Prometheus probe streak crossed threshold but "
            "STAGING_DRILL_WEBHOOK_URL is unset; message would have "
            "been: %s", message,
        )
        return
    body = json.dumps({"text": message}).encode("utf-8")
    req = urllib.request.Request(
        webhook,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        staging_prometheus_probe_webhook_failures_total.inc()
        logger.exception(
            "Failed to post staging Prometheus probe failure to drill "
            "channel; incremented "
            "staging_prometheus_probe_webhook_failures_total so a "
            "remote-write / federated store still surfaces this outage: "
            "%s", exc,
        )


def _post_prometheus_probe_recovery(streak: int, threshold: int) -> None:
    """POST the distinct "Prometheus dependency RECOVERED" message.

    Sent on the first successful probe after a failure streak that had
    already crossed ``threshold`` (so a single transient blip still
    recovers silently). Worded distinctly from the
    dependency-unavailable post, the Alertmanager recovery post, and the
    canary-success message so a drill-channel skim makes the down→up
    transition obvious and closes the loop on the earlier outage post
    without ops having to infer recovery from the absence of new failure
    posts.

    Bumps ``staging_prometheus_probe_webhook_failures_total`` on webhook
    delivery error so a correlated "Prometheus recovered BUT drill
    webhook still broken" window still leaves a breadcrumb a
    remote-write / federated long-term store can see.
    """
    cadence = _prometheus_probe_cadence_seconds()
    duration = _format_outage_duration(streak * cadence)
    base = (_prometheus_base_url() or "").rstrip("/")
    link = base if base else "(STAGING_PROMETHEUS_URL unset)"
    message = (
        f":white_check_mark: Staging Prometheus dependency RECOVERED "
        f"(was down for {duration}).\n"
        f"Liveness/readiness/query probes are passing again after "
        f"{streak} consecutive failed probes (threshold={threshold}, "
        f"~{cadence // 60}m cadence).\n"
        f"Staging Prometheus: {link}\n"
        f"This closes the earlier 'Prometheus dependency UNAVAILABLE' "
        f"post — it is NOT an Alertmanager recovery, a canary success, "
        f"or a routing-check result. The scrape-based escalation stack "
        f"is collecting metrics and evaluating rules again; any "
        f"audit-alert or canary regression suppressed during the outage "
        f"window can now fire. See ops/README.md → 'Staging Prometheus "
        f"uptime probe'."
    )
    logger.warning(
        "staging Prometheus probe RECOVERED after %d consecutive failures "
        "(threshold=%d, outage %s)", streak, threshold, duration,
    )
    webhook = _drill_webhook_url()
    if not webhook:
        logger.error(
            "Staging Prometheus probe recovery could not be delivered; "
            "STAGING_DRILL_WEBHOOK_URL is unset. Message would have "
            "been: %s", message,
        )
        return
    body = json.dumps({"text": message}).encode("utf-8")
    req = urllib.request.Request(
        webhook,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        staging_prometheus_probe_webhook_failures_total.inc()
        logger.exception(
            "Failed to post staging Prometheus probe recovery to drill "
            "channel; incremented "
            "staging_prometheus_probe_webhook_failures_total so a "
            "remote-write / federated store still surfaces this: %s", exc,
        )


@shared_task(name="apps.common.tasks.probe_staging_prometheus")
def probe_staging_prometheus() -> str:
    """Probe staging Prometheus and escalate after sustained outages.

    Runs on a short cadence (see Beat schedule in
    ``jump/settings_staging.py``). Tracks consecutive failures in the
    Django cache so the streak survives Celery worker restarts. Posts a
    distinct dependency-unavailable message to the drill channel only
    after ``STAGING_PROMETHEUS_PROBE_FAILURE_THRESHOLD`` consecutive
    failures, then re-posts every additional threshold-worth of
    consecutive failures so a multi-day outage produces a steady
    low-volume signal rather than a per-run flood.

    On the first successful probe after a streak that had crossed the
    threshold, posts a distinct "dependency RECOVERED (was down for ~X)"
    message that closes the loop on the earlier outage post. A streak
    that never crossed the threshold (single transient blip) recovers
    silently. On any successful probe the streak resets to zero.
    """
    threshold = _prometheus_probe_failure_threshold()
    try:
        _probe_prometheus_health()
    except (urllib.error.URLError, TimeoutError, RuntimeError, ValueError) as exc:
        # ``cache.incr`` requires the key to already exist; seed it on
        # the first failure of a streak.
        try:
            streak = cache.incr(_PROMETHEUS_PROBE_FAILURE_STREAK_CACHE_KEY)
        except ValueError:
            streak = 1
            cache.set(
                _PROMETHEUS_PROBE_FAILURE_STREAK_CACHE_KEY,
                streak,
                _PROMETHEUS_PROBE_STREAK_TTL_SECONDS,
            )
        logger.warning(
            "staging Prometheus probe failed (streak=%d, threshold=%d): %s",
            streak, threshold, exc,
        )
        # Post when first crossing the threshold, then once every
        # ``threshold`` consecutive failures after that. With cadence=5m
        # and threshold=3 that is one post at ~15m of outage, then
        # another at ~30m, ~45m, etc. — bounded volume regardless of how
        # long Prometheus stays down.
        if streak >= threshold and streak % threshold == 0:
            _post_prometheus_probe_failure(streak, threshold, repr(exc))
            return f"failed:posted:streak={streak}"
        return f"failed:streak={streak}"

    # Read the streak BEFORE clearing it: a success that ends a streak
    # which had already crossed the threshold must close the loop on the
    # earlier "dependency UNAVAILABLE" post with a distinct "RECOVERED"
    # message. A streak that never crossed the threshold (single transient
    # blip that never posted) recovers silently — no on-call noise.
    prior = cache.get(_PROMETHEUS_PROBE_FAILURE_STREAK_CACHE_KEY)
    cache.delete(_PROMETHEUS_PROBE_FAILURE_STREAK_CACHE_KEY)
    try:
        prior_streak = int(prior) if prior is not None else 0
    except (TypeError, ValueError):
        prior_streak = 0
    if prior_streak >= threshold:
        _post_prometheus_probe_recovery(prior_streak, threshold)
        logger.info(
            "staging Prometheus probe ok (recovered after streak=%d)",
            prior_streak,
        )
        return f"ok:recovered:streak={prior_streak}"
    logger.info("staging Prometheus probe ok (streak reset)")
    return "ok"


# ── Staging metrics-scraper check-in probe ────────────────────────────────
# The Prometheus deadman rules (``MetricsScrapeAbsent`` /
# ``MetricsScrapeFailing`` in ops/prometheus/audit_alerts.yml) already
# fire when Prometheus stops successfully scraping ``/api/v1/metrics`` —
# the "missed check-in" signal. But those rules only tell ops the scraper
# WENT silent; when the scrape recovers the alert simply stops firing and
# ops is left to infer, from the absence of a new page, that the scraper
# came back. That is exactly the close-the-loop gap the Alertmanager and
# Prometheus uptime probes already fill for their dependencies.
#
# This probe mirrors ``probe_staging_prometheus`` / ``probe_staging_alertmanager``
# exactly — short Beat cadence, consecutive-"not checking in" streak in
# the shared Django cache (so it survives worker restarts), escalate-
# after-threshold with bounded re-posting — but it polls Prometheus'
# synthetic ``up`` series for the audit-metrics scrape job and posts a
# scraper-specific message so on-call can tell "the metrics scraper went
# silent" apart from "Prometheus is down" / "Alertmanager is down" /
# "rule fired late" / "routing regressed".
#
# It posts a distinct "missed check-in" message after the threshold AND —
# the part this probe exists for — a distinct "check-ins RESUMED (was
# silent for ~X)" message on the first successful check-in after a streak
# that had crossed the threshold, closing the loop on the deadman alert.
# A streak that never crossed the threshold (a transient scrape blip)
# resumes silently, so a flapping scrape produces no on-call noise.

_METRICS_SCRAPER_PROBE_FAILURE_STREAK_CACHE_KEY = (
    "staging_metrics_scraper_probe:consecutive_failures"
)
# Same TTL rationale as the other probe streaks: long enough that a streak
# survives the probe cadence under cache pressure, short enough that an
# abandoned streak (Beat entry removed) eventually clears itself.
_METRICS_SCRAPER_PROBE_STREAK_TTL_SECONDS = 7 * 24 * 60 * 60

# Default Prometheus scrape job whose ``up`` series proves /api/v1/metrics
# is being scraped. Mirrors the job the deadman rules watch
# (``up{job="jump-backend-audit-metrics"}`` in audit_alerts.yml).
_DEFAULT_METRICS_SCRAPE_JOB = "jump-backend-audit-metrics"


def _metrics_scrape_job() -> str:
    """Prometheus scrape job whose ``up`` series proves /api/v1/metrics is
    being scraped.

    Mirrors the job the deadman rules watch
    (``up{job="jump-backend-audit-metrics"}``). Overridable via
    ``STAGING_METRICS_SCRAPE_JOB`` so a staging Prometheus that names the
    job differently can point the probe at the right target without a code
    change.
    """
    raw = getattr(settings, "STAGING_METRICS_SCRAPE_JOB", None)
    job = str(raw).strip() if raw is not None else ""
    return job or _DEFAULT_METRICS_SCRAPE_JOB


def _metrics_scraper_probe_failure_threshold() -> int:
    """Consecutive missed check-ins before the probe escalates.

    Configurable via ``STAGING_METRICS_SCRAPER_PROBE_FAILURE_THRESHOLD``.
    Defaults to 3 so that, at a probe run every 5 minutes, the probe only
    escalates after a sustained gap rather than on a single missed scrape.
    """
    raw = getattr(
        settings, "STAGING_METRICS_SCRAPER_PROBE_FAILURE_THRESHOLD", 3
    )
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 3
    return max(1, value)


# Default probe cadence in seconds. Must mirror the Beat schedule for
# ``probe_staging_metrics_scraper`` in ``jump/settings_staging.py``
# (``crontab(minute="*/5")`` → 300s). Only used to translate a failure
# streak into a human-readable "was silent for ~X" estimate on the resume
# post — the probe's escalation logic itself never depends on it.
_METRICS_SCRAPER_PROBE_CADENCE_SECONDS_DEFAULT = 5 * 60


def _metrics_scraper_probe_cadence_seconds() -> int:
    """Probe cadence in seconds, used to estimate silent-window length.

    The resume post reports how long the scraper was silent as
    ``streak × cadence``. The cadence lives in the Beat schedule, not in
    code, so it is exposed here (overridable via
    ``STAGING_METRICS_SCRAPER_PROBE_CADENCE_SECONDS``) to keep the estimate
    accurate if a deployment retunes the schedule — a wrong cadence only
    skews the cosmetic duration text, never whether the probe escalates.
    """
    raw = getattr(
        settings,
        "STAGING_METRICS_SCRAPER_PROBE_CADENCE_SECONDS",
        _METRICS_SCRAPER_PROBE_CADENCE_SECONDS_DEFAULT,
    )
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = _METRICS_SCRAPER_PROBE_CADENCE_SECONDS_DEFAULT
    return max(1, value)


# Default lookback window over which a single successful scrape counts as
# "checking in". 15 minutes matches the deadman rules' window (30× the 30s
# scrape_interval) so the probe and the MetricsScrape* alerts agree on what
# "checking in" means.
_METRICS_SCRAPER_PROBE_LOOKBACK_SECONDS_DEFAULT = 15 * 60


def _metrics_scraper_probe_lookback_seconds() -> int:
    """Window over which one successful scrape counts as "checking in".

    Overridable via ``STAGING_METRICS_SCRAPER_PROBE_LOOKBACK_SECONDS``.
    Defaults to 15m to match the deadman rules so the probe and the
    ``MetricsScrape*`` alerts do not disagree about whether the scraper is
    silent.
    """
    raw = getattr(
        settings,
        "STAGING_METRICS_SCRAPER_PROBE_LOOKBACK_SECONDS",
        _METRICS_SCRAPER_PROBE_LOOKBACK_SECONDS_DEFAULT,
    )
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = _METRICS_SCRAPER_PROBE_LOOKBACK_SECONDS_DEFAULT
    return max(60, value)


def _probe_metrics_scraper_checkin() -> None:
    """Confirm Prometheus has successfully scraped /api/v1/metrics recently.

    Raises on "not checking in" — and on Prometheus being unreachable,
    since without Prometheus we cannot prove the scraper checked in either
    way, so treating that as a pass would re-introduce the blind spot.
    Mirrors the two deadman shapes so the escalation message names the
    actual failure mode:

      * No ``up`` series for the job at all → Prometheus is not even
        attempting the scrape (job removed, target list empty, config
        never loaded) — the ``MetricsScrapeAbsent`` shape.
      * ``up`` exists but has been 0 for the whole lookback window →
        scrapes are attempted but every one fails; post-auth-gate the
        dominant cause is a 404 from a wrong/missing ``METRICS_SCRAPE_TOKEN``
        or a wrong-network scraper — the ``MetricsScrapeFailing`` shape.

    A success (at least one successful scrape in the window) returns None.
    """
    base = _prometheus_base_url()
    if not base:
        raise RuntimeError(
            "STAGING_PROMETHEUS_URL is not configured; the metrics-scraper "
            "check-in probe cannot reach Prometheus to verify the scrape."
        )
    job = _metrics_scrape_job()
    window = _metrics_scraper_probe_lookback_seconds()
    selector = f'max_over_time(up{{job="{job}"}}[{window}s])'
    url = base.rstrip("/") + "/api/v1/query?" + urllib.parse.urlencode(
        {"query": selector}
    )
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise RuntimeError(
            f"Prometheus unreachable while checking the metrics-scraper "
            f"check-in ({selector}): {exc!r}"
        ) from exc
    if not isinstance(payload, dict) or payload.get("status") != "success":
        raise RuntimeError(
            f"Prometheus /api/v1/query for {selector} returned a non-success "
            f"response: {payload!r}; cannot confirm the scraper is checking "
            f"in."
        )
    result = ((payload.get("data") or {}).get("result")) or []
    if not result:
        raise RuntimeError(
            f'No `up` series for job="{job}" in the last {window // 60}m — '
            f"Prometheus is not even attempting to scrape /api/v1/metrics "
            f"(scrape job removed, target list empty, or config never "
            f"loaded). audit_record_failures_total cannot be collected while "
            f"this is true."
        )
    # ``max_over_time`` collapses the window to a single value per series:
    # any series whose max is 1 means the scraper checked in at least once.
    for series in result:
        value = series.get("value") or [None, None]
        if str(value[1]) == "1":
            return
    raise RuntimeError(
        f'job="{job}" has `up` series but every scrape in the last '
        f"{window // 60}m failed (max up==0) — Prometheus is attempting the "
        f"scrape but each one bounces off /api/v1/metrics (post-auth-gate "
        f"usually a 404 from a wrong/missing METRICS_SCRAPE_TOKEN, or a "
        f"wrong-network scraper). No audit counters are being collected."
    )


def _deliver_metrics_scraper_probe_post(message: str, *, kind: str) -> None:
    """Best-effort POST of a scraper-probe message to the drill channel.

    Shared by the missed-check-in and resumed posts. On webhook delivery
    error bumps ``staging_metrics_scraper_probe_webhook_failures_total`` so
    a broken webhook still leaves a breadcrumb a remote-write / federated
    long-term store can see — the local scrape it would otherwise rely on
    is exactly the thing this probe watches going silent. An unset webhook
    is logged loudly rather than silently swallowed.
    """
    webhook = _drill_webhook_url()
    if not webhook:
        logger.error(
            "Staging metrics-scraper probe %s message could not be "
            "delivered; STAGING_DRILL_WEBHOOK_URL is unset. Message would "
            "have been: %s", kind, message,
        )
        return
    body = json.dumps({"text": message}).encode("utf-8")
    req = urllib.request.Request(
        webhook,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        staging_metrics_scraper_probe_webhook_failures_total.inc()
        logger.exception(
            "Failed to post staging metrics-scraper probe %s to drill "
            "channel; incremented "
            "staging_metrics_scraper_probe_webhook_failures_total so a "
            "remote-write / federated store still surfaces this: %s",
            kind, exc,
        )


def _post_metrics_scraper_probe_failure(
    streak: int, threshold: int, last_error: str
) -> None:
    """POST the distinct "metrics scraper MISSED CHECK-IN" message.

    Worded differently from the Alertmanager-probe, Prometheus-probe,
    canary, and routing-check messages so an on-call lead skimming the
    drill channel can tell at a glance that *the scrape of /api/v1/metrics*
    went silent — a distinct failure mode that quietly renders the
    AuditRecordFailures* alerts un-fireable (their counter stops being
    collected) even though Prometheus and Alertmanager are both up.
    """
    job = _metrics_scrape_job()
    base = (_prometheus_base_url() or "").rstrip("/")
    link = base if base else "(STAGING_PROMETHEUS_URL unset)"
    message = (
        f":rotating_light: Staging metrics scraper MISSED CHECK-IN "
        f"(no successful scrape of /api/v1/metrics for {streak} consecutive "
        f"probes, threshold={threshold}).\n"
        f"Last check: {last_error}\n"
        f"Staging Prometheus: {link}\n"
        f"This is NOT a canary / routing / Alertmanager / Prometheus-server "
        f'regression — Prometheus is up but its scrape of /api/v1/metrics '
        f'(job="{job}") is not landing, so audit_record_failures_total and '
        f"the *_webhook_failures_total fallback counters stop advancing and "
        f"the AuditRecordFailures* alerts quietly become un-fireable. "
        f"Post-auth-gate the dominant cause is a wrong/missing "
        f"METRICS_SCRAPE_TOKEN (404) or a wrong-network scraper. See "
        f"ops/README.md → 'Metrics-scraper check-in' and "
        f"runbooks/audit-trail-failures.md → 'Metrics scraper not checking "
        f"in'."
    )
    logger.error(
        "staging metrics-scraper check-in probe FAILED %d consecutive times "
        "(threshold=%d): %s", streak, threshold, last_error,
    )
    _deliver_metrics_scraper_probe_post(message, kind="failure")


def _post_metrics_scraper_probe_recovery(streak: int, threshold: int) -> None:
    """POST the distinct "metrics scraper check-ins RESUMED" message.

    Sent on the first successful check-in after a streak that had already
    crossed ``threshold`` (so a single transient scrape blip still resumes
    silently). Worded distinctly from BOTH the missed-check-in post and the
    Alertmanager / Prometheus recovery posts and the canary success so a
    drill-channel skim makes the silent→checking-in transition obvious and
    closes the loop on the deadman alert without ops having to infer the
    scraper came back from the absence of new pages.
    """
    cadence = _metrics_scraper_probe_cadence_seconds()
    duration = _format_outage_duration(streak * cadence)
    job = _metrics_scrape_job()
    base = (_prometheus_base_url() or "").rstrip("/")
    link = base if base else "(STAGING_PROMETHEUS_URL unset)"
    message = (
        f":white_check_mark: Staging metrics scraper check-ins RESUMED "
        f"(was silent for {duration}).\n"
        f'Prometheus is successfully scraping /api/v1/metrics (job="{job}") '
        f"again after {streak} consecutive missed check-ins "
        f"(threshold={threshold}, ~{cadence // 60}m cadence).\n"
        f"Staging Prometheus: {link}\n"
        f"This closes the earlier 'metrics scraper MISSED CHECK-IN' post — "
        f"it is NOT a Prometheus-server or Alertmanager recovery, a canary "
        f"success, or a routing-check result. audit_record_failures_total is "
        f"being collected again, so the AuditRecordFailures* alerts can fire "
        f"once more; any audit-trail regression hidden during the silent "
        f"window is now visible. See ops/README.md → 'Metrics-scraper "
        f"check-in'."
    )
    logger.warning(
        "staging metrics-scraper check-in probe RESUMED after %d consecutive "
        "missed check-ins (threshold=%d, silent %s)",
        streak, threshold, duration,
    )
    _deliver_metrics_scraper_probe_post(message, kind="recovery")


@shared_task(name="apps.common.tasks.probe_staging_metrics_scraper")
def probe_staging_metrics_scraper() -> str:
    """Probe the metrics-scraper check-in and escalate after sustained gaps.

    Runs on a short cadence (see Beat schedule in
    ``jump/settings_staging.py``). Tracks consecutive missed check-ins in
    the Django cache so the streak survives Celery worker restarts. Posts a
    distinct "missed check-in" message to the drill channel only after
    ``STAGING_METRICS_SCRAPER_PROBE_FAILURE_THRESHOLD`` consecutive missed
    check-ins, then re-posts every additional threshold-worth of misses so
    a multi-day outage produces a steady low-volume signal rather than a
    per-run flood.

    On the first successful check-in after a streak that had crossed the
    threshold, posts a distinct "check-ins RESUMED (was silent for ~X)"
    message that closes the loop on the deadman alert. A streak that never
    crossed the threshold (a transient scrape blip) resumes silently. On
    any successful check-in the streak resets to zero.
    """
    threshold = _metrics_scraper_probe_failure_threshold()
    try:
        _probe_metrics_scraper_checkin()
    except (urllib.error.URLError, TimeoutError, RuntimeError, ValueError) as exc:
        # ``cache.incr`` requires the key to already exist; seed it on the
        # first missed check-in of a streak.
        try:
            streak = cache.incr(_METRICS_SCRAPER_PROBE_FAILURE_STREAK_CACHE_KEY)
        except ValueError:
            streak = 1
            cache.set(
                _METRICS_SCRAPER_PROBE_FAILURE_STREAK_CACHE_KEY,
                streak,
                _METRICS_SCRAPER_PROBE_STREAK_TTL_SECONDS,
            )
        logger.warning(
            "staging metrics-scraper check-in probe missed (streak=%d, "
            "threshold=%d): %s", streak, threshold, exc,
        )
        # Post when first crossing the threshold, then once every
        # ``threshold`` consecutive misses after that — bounded volume
        # regardless of how long the scraper stays silent.
        if streak >= threshold and streak % threshold == 0:
            _post_metrics_scraper_probe_failure(streak, threshold, repr(exc))
            return f"failed:posted:streak={streak}"
        return f"failed:streak={streak}"

    # Read the streak BEFORE clearing it: a success that ends a streak which
    # had already crossed the threshold must close the loop on the earlier
    # "missed check-in" post (and the deadman alert) with a distinct
    # "RESUMED" message. A streak that never crossed the threshold (a single
    # transient scrape blip that never posted) resumes silently — no
    # on-call noise.
    prior = cache.get(_METRICS_SCRAPER_PROBE_FAILURE_STREAK_CACHE_KEY)
    cache.delete(_METRICS_SCRAPER_PROBE_FAILURE_STREAK_CACHE_KEY)
    try:
        prior_streak = int(prior) if prior is not None else 0
    except (TypeError, ValueError):
        prior_streak = 0
    if prior_streak >= threshold:
        _post_metrics_scraper_probe_recovery(prior_streak, threshold)
        logger.info(
            "staging metrics-scraper check-in probe ok (resumed after "
            "streak=%d)", prior_streak,
        )
        return f"ok:resumed:streak={prior_streak}"
    logger.info("staging metrics-scraper check-in probe ok (streak reset)")
    return "ok"


@shared_task(name="apps.common.tasks.check_audit_warning_canary_routing")
def check_audit_warning_canary_routing() -> str:
    """Warning-canary counterpart of ``check_audit_page_canary_routing``.

    Same shape, different action label (``canary.warning``) and rule
    (``AuditRecordFailuresWarning``). Catches the case where a route
    refactor drops the ``action=~"canary\\..*"`` carve-out and the
    warning canary's appear-phase poll starts reporting "did not
    appear" — which would point ops at the rule or the pipeline
    instead of at the routing config that actually changed.
    """
    return _run_canary_routing_check(
        spec=_WARNING_CANARY,
        labels=WARNING_CANARY_ALERT_LABELS,
        deadline_note=(
            "Fix routing before the next warning-canary run or its "
            "appear-phase poll will misreport (\"did not appear\") and "
            "send ops chasing the rule file instead of the routing "
            "config."
        ),
        misconfigured_detail=(
            "STAGING_DRILL_RECEIVER is not configured; the routing check "
            "cannot assert which receiver the warning canary should land "
            "in. Set it in the staging settings module to the Alertmanager "
            "receiver name of the drill-channel webhook."
        ),
    )


# ── Routing-check liveness watchdog ───────────────────────────────────────
# The two routing-check Beat entries (audit-{warning,page}-canary-routing-
# check) are the lead-time-before-canary surface: they catch a route-config
# regression hours before the canary itself would misreport. But that only
# works if the checks actually run. Failure modes that would silence them:
#
#   * Celery Beat is stopped or crash-looping on the staging deployment.
#   * The staging settings module fails to load (import error, missing env)
#     so the Beat entry is never registered.
#   * The task raises before reaching its drill-channel post (an unhandled
#     exception path inside _run_canary_routing_check, a deserialization
#     error in the cache layer, etc.).
#
# In any of those cases the routing check goes silent and the canary's
# own misreport becomes the only signal again — defeating the whole
# lead-time design. To close that gap, each routing-check task records
# a last-success timestamp in the shared Django cache on the "ok" return
# only (above), and this watchdog task runs on its own Beat schedule
# (more frequent than the daily routing checks) to post a distinct
# "routing-check heartbeat missed" message to the drill channel when
# either check hasn't successfully run within its expected window.
#
# Intentionally separate from the routing checks themselves and from the
# Alertmanager probe: a watchdog that lives inside the thing it watches
# cannot detect the thing being dead.

# Cache keys for the per-check last-success timestamps and per-check
# heartbeat-alert throttle entries. Parameterised by the canary action
# label so a regression in one check doesn't silence the alert about
# the other one.
_ROUTING_CHECK_LAST_SUCCESS_KEY_FMT = (
    "audit_canary_routing_check:last_success:{action}"
)
_ROUTING_CHECK_HEARTBEAT_THROTTLE_KEY_FMT = (
    "audit_canary_routing_check:heartbeat_throttle:{action}"
)
# Long enough that a last-success entry survives several missed
# watchdog runs without silently rolling off and looking like a fresh
# outage; short enough that an abandoned check (Beat entry removed)
# eventually clears on its own.
_ROUTING_CHECK_LAST_SUCCESS_TTL_SECONDS = 14 * 24 * 60 * 60

# Action labels for the two routing checks the watchdog covers, paired
# with a short human label used in the drill-channel message. Kept in
# one place so the watchdog cannot drift out of sync with the set of
# routing checks that exist.
_ROUTING_CHECKS_FOR_HEARTBEAT: tuple[tuple[str, str, str], ...] = (
    (
        "canary.warning",
        "warning",
        "apps.common.tasks.check_audit_warning_canary_routing",
    ),
    (
        "canary.page",
        "page",
        "apps.common.tasks.check_audit_page_canary_routing",
    ),
)


def _routing_check_last_success_key(action: str) -> str:
    return _ROUTING_CHECK_LAST_SUCCESS_KEY_FMT.format(action=action)


def _routing_check_heartbeat_throttle_key(action: str) -> str:
    return _ROUTING_CHECK_HEARTBEAT_THROTTLE_KEY_FMT.format(action=action)


def _record_routing_check_success(action: str) -> None:
    """Stamp the per-check last-success timestamp and clear the throttle.

    Clearing the throttle on every success means a check that recovers
    after a stale window and then goes stale again will alert promptly
    on the second outage instead of being suppressed by a stale
    throttle entry left over from the first one.
    """
    cache.set(
        _routing_check_last_success_key(action),
        int(time.time()),
        _ROUTING_CHECK_LAST_SUCCESS_TTL_SECONDS,
    )
    cache.delete(_routing_check_heartbeat_throttle_key(action))


def _routing_check_max_age_seconds() -> int:
    """Window after which a routing check is considered to have gone silent.

    Configurable via ``STAGING_CANARY_ROUTING_CHECK_MAX_AGE_SECONDS``.
    Defaults to 26 hours: each routing check runs daily (01:17 / 02:17
    UTC) so 24h would alert on the slightest scheduling jitter; 26h
    gives ~2h of grace before the watchdog escalates.
    """
    raw = getattr(
        settings, "STAGING_CANARY_ROUTING_CHECK_MAX_AGE_SECONDS", 26 * 60 * 60
    )
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 26 * 60 * 60
    return max(60, value)


def _post_routing_check_heartbeat_failure(
    *,
    action: str,
    label: str,
    task_name: str,
    last_success: int | None,
    age_seconds: int | None,
    max_age_seconds: int,
) -> None:
    """POST the distinct "routing-check heartbeat missed" drill-channel message.

    Worded differently from the canary, routing-failure, and
    Alertmanager-probe messages so an on-call lead skimming the drill
    channel can tell at a glance that the *check itself* went silent —
    a distinct failure mode from "check ran and the route was wrong"
    or "Alertmanager is unreachable". Reuses the canary webhook
    counter on POST error so a correlated "Beat is down AND drill
    webhook is broken" outage still leaves a Prometheus-scraped trail.
    """
    if last_success is None:
        last_seen = "never (no successful run recorded)"
        age_str = f"more than {max_age_seconds // 3600}h"
    else:
        # Render the timestamp in UTC ISO-8601 so an on-call reading
        # the message can compare it against the Beat schedule (which
        # is also defined in UTC) without timezone math.
        from datetime import datetime, timezone as _tz

        last_seen = (
            datetime.fromtimestamp(last_success, tz=_tz.utc).isoformat()
            + " (UTC)"
        )
        age_hours = (age_seconds or 0) / 3600
        age_str = f"{age_hours:.1f}h"
    message = (
        f":warning: Staging routing-check HEARTBEAT MISSED — "
        f"{task_name} (action={action!r}) has not successfully run in "
        f"the last {age_str}; expected at most "
        f"{max_age_seconds // 3600}h between successful runs.\n"
        f"Last successful run: {last_seen}\n"
        f"This is NOT a routing regression and NOT an Alertmanager "
        f"outage — the *check itself* went silent, so a route refactor "
        f"that drops the action=~\"canary\\..*\" carve-out would no "
        f"longer be caught before the {label} canary's next nightly "
        f"run. Likely causes: Celery Beat stopped, staging settings "
        f"module failed to load, or the task raised before reaching "
        f"its drill-channel post. See ops/README.md → 'Staging canary' "
        f"→ 'Routing-check heartbeat watchdog'."
    )
    logger.error(
        "routing-check heartbeat missed for action=%r (task=%s); "
        "last_success_age_seconds=%s, max_age_seconds=%d",
        action, task_name, age_seconds, max_age_seconds,
    )
    webhook = _drill_webhook_url()
    if not webhook:
        logger.error(
            "Routing-check heartbeat watchdog crossed staleness "
            "threshold but STAGING_DRILL_WEBHOOK_URL is unset; "
            "message would have been: %s", message,
        )
        return
    body = json.dumps({"text": message}).encode("utf-8")
    req = urllib.request.Request(
        webhook,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        # Reuse the canary webhook counter (with the matching alert
        # name / severity for the affected check) rather than minting
        # a new metric: from a scrape-based-alerting perspective, "the
        # drill webhook is broken" is the same operational signal
        # regardless of which canary surface tried to post.
        spec = _WARNING_CANARY if action == "canary.warning" else _PAGE_CANARY
        audit_canary_webhook_failures_total.labels(
            alert_name=spec.alert_name, severity=spec.severity,
        ).inc()
        logger.exception(
            "Failed to post routing-check heartbeat failure to drill "
            "channel for action=%r; incremented "
            "audit_canary_webhook_failures_total so the scrape-based "
            "alerting stack still surfaces this outage: %s", action, exc,
        )


@shared_task(name="apps.common.tasks.check_canary_routing_check_heartbeat")
def check_canary_routing_check_heartbeat() -> str:
    """Watchdog: alert if either routing check has gone silent.

    Iterates the two routing-check action labels, reads each one's
    last-success timestamp from the cache, and posts a distinct
    drill-channel message for any check whose last success is older
    than ``STAGING_CANARY_ROUTING_CHECK_MAX_AGE_SECONDS`` (default
    26h, ~2h grace over the 24h cadence). Posts are throttled per
    check via a cache key with TTL == max_age so a sustained outage
    produces at most one drill-channel post per check per window
    instead of one per watchdog run; a successful run clears the
    throttle so a re-outage alerts promptly.

    Returns a short status string per the conventions of the sibling
    tasks above so Beat / task-result dashboards can distinguish
    "everything healthy", "stale but throttled", and "stale and
    posted this run" without reading the logs.
    """
    # External liveness signal FIRST, before any branch that could
    # raise. The watchdog protects the routing checks from going
    # silent, but the watchdog is itself just another Beat entry — if
    # Beat is stopped, the staging settings module fails to load, or
    # the body of this task raises, the watchdog goes silent and the
    # routing checks become unmonitored again with no signal at all.
    # The Prometheus alert in ops/prometheus/audit_alerts.yml
    # (``RoutingCheckHeartbeatWatchdogAbsent``) fires when this
    # counter stops advancing, which is the ONLY external signal that
    # the watchdog itself is alive. Increment first so a mid-task
    # exception still leaves a check-in trail; the watchdog's
    # functional behaviour (post on stale checks) is allowed to fail
    # without taking the liveness signal down with it.
    routing_check_heartbeat_watchdog_runs_total.inc()
    max_age = _routing_check_max_age_seconds()
    now = int(time.time())
    stale: list[tuple[str, str, str, int | None, int | None]] = []
    for action, label, task_name in _ROUTING_CHECKS_FOR_HEARTBEAT:
        last_raw = cache.get(_routing_check_last_success_key(action))
        last = int(last_raw) if last_raw is not None else None
        age = (now - last) if last is not None else None
        if last is None or age is None or age > max_age:
            stale.append((action, label, task_name, last, age))
    if not stale:
        logger.info(
            "routing-check heartbeat watchdog ok "
            "(both checks within %dh window)", max_age // 3600,
        )
        return "ok"
    posted: list[str] = []
    throttled: list[str] = []
    for action, label, task_name, last, age in stale:
        throttle_key = _routing_check_heartbeat_throttle_key(action)
        if cache.get(throttle_key):
            throttled.append(action)
            continue
        _post_routing_check_heartbeat_failure(
            action=action,
            label=label,
            task_name=task_name,
            last_success=last,
            age_seconds=age,
            max_age_seconds=max_age,
        )
        cache.set(throttle_key, 1, max_age)
        posted.append(action)
    parts: list[str] = []
    if posted:
        parts.append("posted=" + ",".join(posted))
    if throttled:
        parts.append("throttled=" + ",".join(throttled))
    return "stale:" + ";".join(parts)

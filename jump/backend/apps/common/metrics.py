"""Cross-worker metrics registry.

Counters are backed by ``prometheus_client`` and configured for
multiprocess mode so that values aggregate across all gunicorn workers
on a host. ``GET /api/v1/metrics`` exposes the fleet-wide totals in
Prometheus text exposition format.

Multiprocess mode is driven by the ``PROMETHEUS_MULTIPROC_DIR``
environment variable. Django settings ensure that variable is set and
the directory is wiped on each process start (so worker restarts don't
double-count from stale shard files). If the variable is unset (e.g.
in tests or ``manage.py`` invocations) ``prometheus_client`` falls
back to a single in-process registry, which is fine for that mode.
"""

from __future__ import annotations

from prometheus_client import Counter

audit_record_failures_total = Counter(
    "audit_record_failures_total",
    "Number of audit-trail writes that raised an exception in apps.common.audit.record().",
    labelnames=("action", "entity_type"),
)

# Secondary escalation path for the staging audit-alert canary. The
# canary's primary failure channel is a POST to STAGING_DRILL_WEBHOOK_URL,
# but if that webhook itself is broken (DNS error, 5xx, wrong URL) the
# failure would otherwise survive only as a log line. Incrementing this
# counter on every webhook delivery failure means the same Prometheus
# scrape that already collects audit_record_failures_total will also
# surface canary webhook outages, so a broken webhook cannot silently
# swallow a real canary (and therefore a real alert-rule regression).
audit_canary_webhook_failures_total = Counter(
    "audit_canary_webhook_failures_total",
    "Number of times the staging audit-alert canary failed to deliver its "
    "failure notification to the drill-channel webhook.",
    labelnames=("alert_name", "severity"),
)

# Secondary escalation path for the staging Alertmanager uptime probe.
# The probe's primary failure channel is a POST to STAGING_DRILL_WEBHOOK_URL
# after N consecutive probe failures, but if that webhook itself is broken
# (DNS error, 5xx, wrong URL) ops would never learn the dependency went
# silent. Incrementing this counter on every probe-webhook delivery failure
# means the same Prometheus scrape that already collects
# audit_record_failures_total will also surface "Alertmanager probe AND
# drill webhook are both broken" — i.e. the worst-case correlated outage.
staging_alertmanager_probe_webhook_failures_total = Counter(
    "staging_alertmanager_probe_webhook_failures_total",
    "Number of times the staging Alertmanager uptime probe failed to "
    "deliver its dependency-unavailable notification to the drill-channel "
    "webhook.",
)

# Secondary escalation path for the staging Prometheus uptime probe.
# The two nightly canaries, the routing checks, and the Alertmanager
# probe all assume staging Prometheus is reachable on the cadence they
# run. The "scrape target down" pre-check inside the canary only runs
# nightly, so if staging Prometheus itself (the server, not the scrape
# target) goes silent between canary runs nothing notices for up to 24
# hours. The Prometheus uptime probe closes that gap on a short cadence;
# its primary failure channel is a POST to STAGING_DRILL_WEBHOOK_URL
# after N consecutive probe failures, but if that webhook itself is
# broken (DNS error, 5xx, wrong URL) ops would never learn Prometheus
# went silent. Incrementing this counter on every probe-webhook delivery
# failure means the same Prometheus scrape that already collects
# audit_record_failures_total would surface "Prometheus probe AND drill
# webhook are both broken" — except that scrape itself depends on
# Prometheus being up, so this counter is the breadcrumb a remote-write
# / federated long-term store can still see for the worst-case
# correlated outage.
staging_prometheus_probe_webhook_failures_total = Counter(
    "staging_prometheus_probe_webhook_failures_total",
    "Number of times the staging Prometheus uptime probe failed to "
    "deliver its dependency-unavailable notification to the drill-channel "
    "webhook.",
)

# Secondary escalation path for the staging metrics-scraper check-in
# probe. The Prometheus deadman rules (MetricsScrapeAbsent /
# MetricsScrapeFailing) already fire when Prometheus stops successfully
# scraping /api/v1/metrics, but they only say the scraper went silent;
# the probe (``apps.common.tasks.probe_staging_metrics_scraper``) closes
# the loop with a distinct "check-ins RESUMED" message when the scrape
# recovers. Its primary delivery channel is a POST to
# STAGING_DRILL_WEBHOOK_URL; if that webhook itself is broken (DNS error,
# 5xx, wrong URL) ops would never learn the scraper went silent or came
# back. Incrementing this counter on every probe-webhook delivery failure
# means a "scraper missed check-in AND drill webhook broken" correlated
# outage still leaves a breadcrumb a remote-write / federated long-term
# store can see (the local scrape it would otherwise rely on is exactly
# the thing that is down).
staging_metrics_scraper_probe_webhook_failures_total = Counter(
    "staging_metrics_scraper_probe_webhook_failures_total",
    "Number of times the staging metrics-scraper check-in probe failed to "
    "deliver its missed-check-in / resumed notification to the drill-channel "
    "webhook.",
)

# External liveness signal for the routing-check heartbeat watchdog.
# The watchdog (``check_canary_routing_check_heartbeat``) protects the
# two routing-check Beat entries from going silent, but the watchdog is
# itself just another Beat entry — if Celery Beat stops, the staging
# settings module fails to load, or the watchdog task raises before
# reaching its drill-channel post, the watchdog itself goes silent and
# the routing checks become unmonitored again with no signal at all
# (the same gap the watchdog was added to close, one level up). The
# watchdog increments this counter once per invocation, BEFORE any
# branch that might raise, so the same Prometheus scrape that collects
# audit_record_failures_total can carry an ``absent()``-style "watchdog
# has not checked in" alert. The audit alerts rule file pairs this
# counter with such an alert so a dead watchdog still pages — without
# it, an on-call lead would have no way to distinguish "watchdog is
# healthy and routing checks are fine" from "watchdog has been dead
# for a week and we have no idea what the routing checks are doing".
routing_check_heartbeat_watchdog_runs_total = Counter(
    "routing_check_heartbeat_watchdog_runs_total",
    "Number of times the routing-check heartbeat watchdog "
    "(apps.common.tasks.check_canary_routing_check_heartbeat) has been "
    "invoked. Used as an external liveness signal: an absent() alert "
    "fires if this counter stops advancing, which means the watchdog "
    "itself has gone silent and the routing checks are unmonitored.",
)

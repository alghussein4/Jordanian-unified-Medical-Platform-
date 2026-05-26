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

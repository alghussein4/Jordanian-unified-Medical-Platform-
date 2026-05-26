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

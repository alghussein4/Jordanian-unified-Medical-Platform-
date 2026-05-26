# Audit-trail failure metric

The audit trail in `apps/common/audit.py` is best-effort: a failure to
write an `AuditEntry` is logged but never raised to the caller. To make
sure ops notices when audit writes start dropping, every caught
exception in `record()` increments a process-local counter.

## Counter

- **Name:** `audit_record_failures_total`
- **Type:** Prometheus counter (monotonic, per-process)
- **Labels:** `action`, `entity_type`
- **Source:** `apps/common/metrics.py`
- **Incremented at:** the `except Exception` branch of `apps.common.audit.record()`

## Scrape endpoint

`GET /api/v1/metrics` returns all registered counters in Prometheus
text exposition format. No authentication — scrape it from inside the
deployment network (or front it with a network ACL if the API is
exposed to the public internet). Values are per gunicorn worker, so a
Prometheus scrape will land on one worker at a time; alert on `rate()`
across the fleet rather than absolute values from any single worker.

Example output:

```
# HELP audit_record_failures_total Number of audit-trail writes that raised an exception in apps.common.audit.record().
# TYPE audit_record_failures_total counter
audit_record_failures_total{action="note.create",entity_type="ClinicalNote"} 3
```

## What "normal" looks like

In a healthy deployment, `audit_record_failures_total` should be flat
at zero. Audit writes share the request's `transaction.atomic` block
and use the same database connection as the audited write, so the only
realistic failure modes are:

- the DB connection dropping mid-request,
- a schema/migration mismatch (e.g. an old worker writing against a
  newer `AuditEntry` shape, or vice versa),
- a serialization/JSON error on the `before`/`after` payload.

Any of those should be rare. A non-zero rate sustained for more than a
few minutes is a real incident: the audit trail is silently dropping
rows even though user-facing writes are still succeeding.

## Suggested alerts

Tune the thresholds to your traffic, but a reasonable starting point:

- **Warning** — `sum(rate(audit_record_failures_total[5m])) > 0`
  for 10 minutes. Any sustained failure rate is abnormal.
- **Page** — `sum(rate(audit_record_failures_total[5m])) > 0.1`
  (≈ 30 dropped audit rows in 5 minutes) for 5 minutes, or any
  single-minute increase greater than the count of audited writes you
  would expect at that hour. Hospital-grade audit requires loud
  failure here, not silent drops.

Break down by label when alerting fires:

```
sum by (action, entity_type) (rate(audit_record_failures_total[15m]))
```

A spike isolated to a single `(action, entity_type)` pair usually
points at a schema or serializer regression for that entity. A spike
across all labels usually points at the database (connection pool,
failover, disk full).

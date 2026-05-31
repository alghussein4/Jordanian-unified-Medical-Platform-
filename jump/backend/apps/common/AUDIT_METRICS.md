# Audit-trail failure metric

The audit trail in `apps/common/audit.py` is best-effort: a failure to
write an `AuditEntry` is logged but never raised to the caller. To make
sure ops notices when audit writes start dropping, every caught
exception in `record()` increments a Prometheus counter.

## Counter

- **Name:** `audit_record_failures_total`
- **Type:** Prometheus counter (monotonic, aggregated across workers)
- **Labels:** `action`, `entity_type`
- **Source:** `apps/common/metrics.py` (built on `prometheus_client`)
- **Incremented at:** the `except Exception` branch of `apps.common.audit.record()`

## Scrape endpoint

`GET /api/v1/metrics` returns all registered counters in Prometheus
text exposition format. Counter values are aggregated across every
gunicorn worker on the host via `prometheus_client`'s multiprocess
mode, so a single scrape returns the fleet-wide total and you can
alert on absolute values, not just per-worker rates. The setup that
makes this work:

- `PROMETHEUS_MULTIPROC_DIR` is set in `jump/settings.py` (default
  `<BASE_DIR>/.prometheus_multiproc`). Workers write per-process shard
  files there; `MetricsView` folds them with `MultiProcessCollector`
  at scrape time.
- `jump/gunicorn.conf.py` wipes that directory in the master before
  forking (so a previous boot's shards never bleed in) and calls
  `multiprocess.mark_process_dead(pid)` on every `child_exit` so a
  restarted worker's gauges don't double-count. Counters survive a
  worker exit, which is the behaviour we want for an audit trail.

Counter values reset to zero only when the entire gunicorn master is
restarted (deploy, host reboot). They do NOT reset when an individual
worker is recycled.

### Access control

Counter values are operational, not sensitive, but enumerating the
labels still leaks traffic shape (which actions and entity types the
system handles, and roughly how often things fail). The endpoint is
therefore not anonymous-public. Access rules, in order:

1. **Loopback (`127.0.0.1` / `::1`) is always allowed.** Covers
   same-host Prometheus sidecars and local development with no
   configuration. `REMOTE_ADDR` is checked directly; `X-Forwarded-For`
   is deliberately ignored so a public client cannot spoof its way in.
2. **Bearer token.** Any non-loopback request must send
   `Authorization: Bearer <token>` where `<token>` matches the
   `METRICS_SCRAPE_TOKEN` environment variable. The comparison uses
   `hmac.compare_digest` to avoid timing leaks.
3. **Anything else gets a `404`** (not `401`) so a public scanner
   cannot even confirm the endpoint exists.

If `METRICS_SCRAPE_TOKEN` is unset, only loopback requests succeed —
public deployments must either front the endpoint with a network ACL
and scrape via loopback, or set the token and configure their scraper
to send it.

#### Local development

No configuration is required. `runserver` binds to `127.0.0.1`, so
`curl http://localhost:8000/api/v1/metrics` (or scraping through the
Vite/edge proxy on the same host) Just Works.

#### Production

Set `METRICS_SCRAPE_TOKEN` to a long random string and configure
Prometheus with a matching `authorization` block:

```yaml
scrape_configs:
  - job_name: jump-backend
    metrics_path: /api/v1/metrics
    authorization:
      type: Bearer
      credentials_file: /etc/prometheus/jump_metrics_token
    static_configs:
      - targets: ["jump-backend.internal:8000"]
```

Rotate the token by setting the env var, rolling the gunicorn workers,
then updating Prometheus.

Example output:

```
# HELP audit_record_failures_total Number of audit-trail writes that raised an exception in apps.common.audit.record().
# TYPE audit_record_failures_total counter
audit_record_failures_total{action="note.create",entity_type="ClinicalNote"} 3.0
```

Counter values reset to zero when the entire gunicorn master is
restarted (deploy, host reboot). They do NOT reset when an individual
worker is recycled.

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

## Wired-up monitoring

The scrape job, long-term ship-out, alert rules, and dashboard panel
that implement the guidance above live in `jump/backend/ops/`:

- `ops/prometheus/scrape.yml` — Prometheus scrape job for
  `/api/v1/metrics`.
- `ops/prometheus/remote_write.yml` — `remote_write` block that
  forwards `audit_record_failures_total` from the local Prometheus
  to a long-term metrics backend (Mimir / Thanos / Grafana Cloud /
  any Prometheus-compatible `/api/v1/write`). Counter values still
  reset at the source on gunicorn-master restart, but the long-term
  store keeps the pre-reset samples so a 30d+ `increase()` /
  `rate()` query stays correct across deploys and host reboots.
- `ops/prometheus/audit_alerts.yml` — `AuditRecordFailuresWarning`
  and `AuditRecordFailuresPage` rules, broken down by `action` and
  `entity_type`, plus the `jump-metrics-scrape` group's
  `MetricsScrapeAbsent` / `MetricsScrapeFailing` deadman rules. The
  audit rules can only fire while `/api/v1/metrics` is being scraped
  successfully, so a misconfigured scraper (wrong
  `METRICS_SCRAPE_TOKEN`, wrong network) would silently blind them.
  The deadman rules watch the scrape itself (Prometheus's `up`
  series) and distinguish "no scrapes at all" (`MetricsScrapeAbsent`)
  from "scrapes attempted but rejected — e.g. 404 for a bad token"
  (`MetricsScrapeFailing`). Runbook covers rotating the token and
  re-pointing the scraper.
- `ops/grafana/audit_trail_dashboard.json` — Grafana dashboard with
  the `rate(audit_record_failures_total[5m])` panel on-call uses to
  confirm "normal = flat zero" at a glance. Default time range is
  30d so the long-term store's history is visible from the moment
  the dashboard opens.

See `ops/README.md` for how to load each file into the ops cluster.

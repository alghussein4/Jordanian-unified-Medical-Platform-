# Ops configuration

Deployment-side configuration for monitoring the JUMP backend. These
files are consumed by the Prometheus and Grafana instances that run in
the ops cluster, not by Django itself — they live in the repo so the
scrape job, alert rules, and dashboard panel that watch
`audit_record_failures_total` are version-controlled alongside the
counter they observe.

## Files

- `prometheus/scrape.yml` — scrape job pointed at
  `GET /api/v1/metrics`. Drop into the Prometheus server's
  `scrape_configs` (or include via `scrape_config_files`). Update the
  `targets` entry to the deployment's internal hostname.
- `prometheus/audit_alerts.yml` — `AuditRecordFailuresWarning` and
  `AuditRecordFailuresPage` alert rules, broken down by `action` and
  `entity_type`. Thresholds match the guidance in
  `apps/common/AUDIT_METRICS.md`. Update the `runbook` annotation URL
  to point at your runbook before loading.
- `grafana/audit_trail_dashboard.json` — importable Grafana dashboard
  with the `rate(audit_record_failures_total[5m])` panel on-call uses
  to confirm "normal = flat zero" at a glance, plus a 1h total and a
  per-label breakdown table.

## How to apply

1. Add `prometheus/scrape.yml` to the Prometheus server config and
   reload (`SIGHUP` or `/-/reload`).
2. Add `prometheus/audit_alerts.yml` under `rule_files:` and reload.
   Verify in the Prometheus UI that both rules are listed under
   `jump-audit-trail` and evaluating without errors.
3. In Grafana, **Dashboards → Import** and upload
   `grafana/audit_trail_dashboard.json`. Select the Prometheus
   datasource that scrapes the backend.

## Auth note

`/api/v1/metrics` is unauthenticated by design (see
`AUDIT_METRICS.md`). Make sure the scrape target is reachable only
from inside the deployment network, or front it with a network ACL.

# Runbook: Audit-trail failures

This runbook covers the `AuditRecordFailuresWarning` and
`AuditRecordFailuresPage` alerts defined in
`jump/backend/ops/prometheus/audit_alerts.yml`. Background on the
underlying counter lives in `jump/backend/apps/common/AUDIT_METRICS.md`.

## What the alert means

Both alerts fire on `audit_record_failures_total{service="jump-backend"}`,
broken down by `action` and `entity_type`:

- **`AuditRecordFailuresWarning` (severity: warning)** — the failure
  rate has been above 0 for 10 minutes. At least one audit row is being
  dropped roughly every few minutes for the labelled action/entity.
- **`AuditRecordFailuresPage` (severity: page)** — the failure rate has
  exceeded 0.1/s for 5 minutes, i.e. ~30+ audit rows dropped in that
  window. User-facing writes are still succeeding but the audit trail
  for them is being lost silently. This is a hospital-grade compliance
  issue and pages on-call.

Either alert means: the application accepted a write, but the matching
row in the audit log was not persisted. The user sees success; the
auditor sees a hole.

## How to confirm it's real

1. **Check the counter directly.** In Grafana (or `promtool query`),
   run:

   ```
   sum by (action, entity_type) (
     rate(audit_record_failures_total{service="jump-backend"}[5m])
   )
   ```

   Confirm the series matching the alert's `action` / `entity_type`
   labels is genuinely non-zero and sustained, not a single spike that
   has already recovered.

2. **Rule out a scraper outage.** A stuck or failing scrape can make
   rates look artificially flat or spiky. Check that the scrape job in
   `prometheus/scrape.yml` is `up == 1` for the `jump-backend` target
   and that the staging scraper liveness probe is green. If the
   scraper is down, treat the audit alert as unreliable until it
   recovers.

3. **Cross-check the application logs.** Audit write failures log a
   structured error from `apps/common` audit code. Filter backend logs
   for that error and confirm the timestamps line up with the alert
   window and the labelled `action` / `entity_type`.

## First three things to check

1. **Database connectivity to the audit store.** The audit writer
   shares the primary Postgres connection pool. Check pool saturation,
   recent connection errors, and whether a failover or migration is in
   progress. A full pool or a read-only replica being targeted will
   drop audit rows while user writes (which retry) still succeed.

2. **Recent deploys / migrations touching the audit schema.** Look at
   the last deploy that landed before the alert started firing. A
   schema change to the `audit_*` tables, a renamed column, or a model
   change in `apps/common` audit code can cause inserts to raise and
   be swallowed by the audit writer's safety net. Roll back or
   forward-fix the migration.

3. **The labelled `action` / `entity_type` itself.** The alert labels
   tell you exactly which audit path is failing. Grep for that action
   in `apps/common` audit handlers and the calling site — a recently
   added entity type with a missing serializer, an oversized payload
   being rejected by a column length constraint, or a NOT NULL field
   the caller stopped populating are the common shapes here.

If none of the above explains it, escalate to the backend on-call
secondary and preserve the failing rows' surrounding logs before they
rotate.

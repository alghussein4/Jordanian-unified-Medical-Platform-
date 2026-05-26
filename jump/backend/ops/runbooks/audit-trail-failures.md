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

## Routing-check heartbeat watchdog absent

This section covers the `RoutingCheckHeartbeatWatchdogAbsent` alert
defined in `jump/backend/ops/prometheus/audit_alerts.yml`. Background
on what the watchdog protects and why its liveness is a separate
external signal lives in `jump/backend/ops/README.md` under
"Routing-check heartbeat watchdog" and "Watchdog's own liveness
signal".

### What the alert means

The alert fires on `routing_check_heartbeat_watchdog_runs_total`,
which is incremented as the **first statement** inside the
`apps.common.tasks.check_canary_routing_check_heartbeat` task body —
before any cache lookup or settings read that might raise. The rule
fires when either:

- `absent(routing_check_heartbeat_watchdog_runs_total)` — the counter
  is not present at all (the metric was never registered, e.g. the
  staging settings module failed to load and the watchdog task was
  never imported), or
- `increase(...[3h]) == 0` — the counter has not advanced in 3h.
  Beat cadence is `:37` of every hour, so 3h is ~3x the normal
  cadence; a single missed run from a transient scrape blip does not
  page, ~2 consecutive missed runs do.

A firing alert means **the watchdog task itself is not running at
all** — not "the watchdog ran and the underlying routing check is
silent". The routing checks that the watchdog protects are now
unmonitored: a route-config drift would no longer be caught before
the next nightly canary run.

This is a **drill-channel** alert (`severity: warning`), not a real
on-call page. The protected signal is itself a drill-grade signal,
so the watchdog's death is too.

### How to confirm it's real

1. **Check the counter directly.** In Prometheus / Grafana:

   ```
   routing_check_heartbeat_watchdog_runs_total{service="jump-backend"}
   ```

   If the series is missing entirely, the `absent()` branch fired —
   the metric is not being exported. If the series is present but
   flat, the `increase(...[3h]) == 0` branch fired — the task is not
   running. The two cases have different root causes (see below).

2. **Rule out a scraper outage.** A stuck or failing scrape can flat-
   line a counter that is in fact still advancing on the backend. As
   with the audit alerts above, check that the `jump-backend` scrape
   target is `up == 1`. If the scraper is down, treat this alert as
   unreliable until it recovers — and expect the metrics-scraper
   check-in alert to be firing alongside it.

### Likely causes, in order of probability

Work top-to-bottom — earlier causes are both more common and
cheaper to rule out.

1. **Celery Beat is stopped or unhealthy.** The watchdog is just
   another Beat entry (`audit-canary-routing-check-heartbeat` at
   `:37` of every hour, registered in `jump/settings_staging.py`).
   If Beat is down, *every* scheduled task stops — not just this
   one. Check:

   - Is the staging Beat process / workflow running?
   - Are the warning / page routing-check Beat entries
     (`audit-warning-canary-routing-check` at 01:17 UTC,
     `audit-page-canary-routing-check` at 02:17 UTC) also silent?
     Their `audit_canary_routing_check:last_success:<action>` cache
     entries should have advanced in the last ~24h. If they have
     not, that confirms Beat-wide silence rather than a watchdog-
     specific failure.
   - Beat scheduler logs around the most recent `:37` of the hour —
     a missing "sending due task audit-canary-routing-check-
     heartbeat" line is the smoking gun.

   Fix: restart staging Beat and confirm the next `:37` tick
   advances the counter.

2. **Staging settings module failed to load.** The watchdog task,
   its Beat entry, and the metric registration all live behind the
   `jump.settings_staging` import. A `SyntaxError`, missing env var
   referenced at module top-level, or import error in
   `apps.common.tasks` keeps the task from being registered at all
   — which surfaces as the `absent()` branch of the alert (no
   counter ever appears), not the "flat counter" branch. Check:

   - Did a recent deploy touch `jump/settings_staging.py`,
     `apps/common/tasks.py`, or anything they import?
   - Staging Beat / worker startup logs for an import-time
     traceback. If Beat crashed at startup, every Beat entry is
     silent, not just this one — but the `absent()` shape of the
     alert is the strongest hint that the metric never registered.

   Fix: revert the offending change or land the missing env var,
   redeploy, confirm Beat starts cleanly and the counter appears.

3. **Watchdog task is raising before the increment.** The counter
   is bumped as the first statement inside the task body
   *specifically* so a mid-task exception still leaves a check-in
   trail. The only way the task runs without bumping the counter is
   if it raises **before** the first body statement — i.e. at
   import / decoration time of the task itself, or inside Celery's
   task wrapper. Check:

   - Celery worker logs (not Beat — Beat dispatches, the worker
     executes) for tracebacks tagged
     `apps.common.tasks.check_canary_routing_check_heartbeat`
     around `:37` of the hour.
   - A recent change to the task's decorator, signature, or any
     module-level code path it touches at registration time.

   Fix: read the traceback, fix the regression, redeploy worker.
   Until then, treat the routing checks as unmonitored.

4. **The `/api/v1/metrics` endpoint is broken or unreachable on the
   backend.** If the task is running and bumping the counter in
   process memory but Prometheus can't scrape the endpoint, the
   counter will appear flat (or absent on a cold scraper). The
   metrics-scraper check-in alert should fire alongside this one in
   that case; if it is, fix the scrape problem first and this alert
   will resolve on its own.

If none of the above explains it, escalate to the backend on-call
secondary. While the watchdog is silent the two routing-check Beat
entries are unmonitored, so a route-config regression landing in the
same window will only be caught by the next nightly canary run —
worth flagging in `drill_log.md` under a
`routing-check watchdog outage` entry so the next drill explicitly
re-verifies routing.

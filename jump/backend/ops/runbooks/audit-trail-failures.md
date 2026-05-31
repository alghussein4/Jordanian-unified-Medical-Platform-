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

## Staging Alertmanager probe webhook failing

This section covers the `StagingAlertmanagerProbeWebhookFailing` alert
defined in `jump/backend/ops/prometheus/audit_alerts.yml`. Background on
the probe that emits the underlying counter lives in
`jump/backend/ops/README.md` under
[Staging Alertmanager uptime probe](../README.md#staging-alertmanager-uptime-probe).

### What the alert means

The staging Alertmanager uptime probe
(`apps.common.tasks.probe_staging_alertmanager`) runs every 15 minutes
and, when staging Alertmanager has been unreachable past the failure
threshold, posts a "dependency UNAVAILABLE" message to the **drill
channel**. That post is the fallback signal for "staging Alertmanager is
down". This alert fires when *that fallback itself fails to deliver* —
the probe tried to POST to the drill-channel webhook and the POST
errored. When that happens the probe increments
`staging_alertmanager_probe_webhook_failures_total`
(`apps.common.metrics`), the one place the failure survives once both
push channels are gone, and the rule pages on **any** increase over the
last hour.

A firing alert therefore means a **correlated worst-case outage**:
staging Alertmanager is down (so the canaries / routing checks already
can't page through it) **and** the drill-channel webhook the probe falls
back to is also broken. Both of on-call's alerting paths are dark at the
same time. This counter is the only remaining signal, so it pages
directly (`severity: page`) rather than going to the drill channel like
the watchdog — the drill channel is, by definition, the thing that just
failed.

Because it requires two independent dependencies to be down together,
this alert is rare. Treat any firing as a real, high-priority incident:
until it clears, assume **no automated alert can reach on-call through
the normal staging paths**.

### How to confirm it's real

1. **Check the counter directly.** In Prometheus / Grafana:

   ```
   increase(staging_alertmanager_probe_webhook_failures_total{service="jump-backend"}[1h])
   ```

   A non-zero value confirms the probe recorded at least one failed
   drill-channel POST in the window. Because the probe only attempts the
   post after crossing the failure threshold (default 3 consecutive
   failures → ~45 minutes of Alertmanager downtime), a non-zero counter
   means the probe has *already* been trying to warn you about an
   Alertmanager outage and could not.

2. **Confirm staging Alertmanager is actually down.** This alert only
   fires once the probe is in its "dependency unavailable" path, so
   staging Alertmanager should itself be unreachable. From a host inside
   the deployment network:

   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' \
     https://staging-alertmanager.internal:443/api/v2/status
   ```

   A non-2xx, a connection/DNS/timeout error, or a body missing the
   `config` block all count as down (the probe treats a half-up
   Alertmanager as unhealthy). If Alertmanager is in fact **up**, the
   probe's streak should reset on its next run and this alert will stop
   reproducing — focus on the webhook leg below.

3. **Reproduce the drill-channel webhook delivery.** The POST failure is
   the second half of the outage. Send a harmless test payload to the
   drill-channel webhook URL the probe uses (read it from the staging
   secret store — never paste it into the repo or logs):

   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' \
     -X POST -H 'Content-Type: application/json' \
     -d '{"text":"probe webhook connectivity test"}' \
     "$DRILL_CHANNEL_WEBHOOK_URL"
   ```

   A 401/403/404 points at a rotated or expired webhook URL; a
   connection/DNS/timeout points at a network change. A 2xx here while
   the alert keeps firing suggests the failure was transient or the
   probe is using a different/stale URL than the one you tested.

### Likely causes, in order of probability

Work top-to-bottom — earlier causes are both more common and cheaper to
rule out.

1. **Drill-channel webhook URL rotated or expired.** Webhook URLs for
   chat integrations are revoked when a channel/integration is
   reconfigured or a token ages out. The probe is still POSTing to the
   old URL, which now 401/403/404s. **Fix:** mint a fresh webhook URL in
   the drill channel's integration, update it in the staging secret
   store (the value the probe reads — never commit it), and roll the
   Celery workers so the new value is picked up. Re-run the step-3 curl
   to confirm a 2xx.

2. **A network change took out both endpoints at once.** A firewall /
   egress / DNS / cert change in the staging network can sever the path
   to staging Alertmanager *and* the outbound path to the drill-channel
   webhook simultaneously — which is exactly the correlated shape this
   alert is built to catch. **Fix:** find the change (recent network /
   infra deploy, cert rotation, egress ACL edit) and revert or correct
   it. Both legs should recover together; confirm with the step-2 and
   step-3 curls.

3. **Broader staging outage.** If staging as a whole is degraded (the
   environment is mid-deploy, a node pool is down, DNS for the whole
   `.internal` zone is broken), both dependencies can be collateral
   damage. **Fix:** treat this as the umbrella incident — restore
   staging, and this alert resolves once the probe can both reach
   Alertmanager and deliver to the drill channel again.

### Recovery and clearing the alert

The alert fires on `increase(...[1h]) > 0`, so it resolves on its own
once an hour has passed with **no new** webhook-POST failures — i.e.
once the probe can deliver to the drill channel again (whether because
the webhook URL is fixed or because Alertmanager recovered and the probe
stopped trying to post). You do not need to reset the counter; just stop
the failures.

While this alert is active, **on-call has no working automated staging
alert path**. Until both legs are confirmed healthy, watch the affected
signals manually (check the audit / canary dashboards directly rather
than waiting to be paged), and log the correlated outage in
`drill_log.md` under a `both alert channels dark` entry so the next
drill explicitly re-verifies that the probe can both reach staging
Alertmanager and post to the drill channel.

If neither the webhook nor the network nor a staging-wide outage
explains a firing alert, escalate to the backend on-call secondary and
preserve the probe's surrounding worker logs (filter for
`apps.common.tasks.probe_staging_alertmanager`) before they rotate.

## Metrics scraper not checking in

Every audit-failure alert above evaluates against
`audit_record_failures_total`, which only exists in Prometheus if the
`/api/v1/metrics` endpoint is being scraped successfully. Now that the
endpoint is auth-gated, a misconfigured scraper (wrong
`METRICS_SCRAPE_TOKEN`, or pointed at the wrong network) stops pulling
counters **silently**: the audit alerts go to "no data", which renders
as not-firing, and on-call sees green while the audit trail could be
dropping rows unseen. These two rules are a deadman on the scrape
itself so that *the scraper breaking* is loud, not silent.

Both fire on Prometheus's synthetic `up{job="jump-backend-audit-metrics"}`
series and both mean **"no successful scrape of `/api/v1/metrics` in
15 minutes"** (15m = 30× the 30s `scrape_interval`, so transient
blips do not fire). They split the two failure shapes:

### MetricsScrapeAbsent

`absent(up{job="jump-backend-audit-metrics"})` for 15m — Prometheus is
emitting **no `up` series at all** for the scrape job. It is not even
attempting the scrape. Likely causes:

- the `jump-backend-audit-metrics` scrape job was removed from the
  Prometheus config, or its `static_configs` target list is empty;
- the scrape config file (`prometheus/scrape.yml`) failed to load on
  the last reload (check `promtool check config` and the Prometheus
  `/-/reload` logs);
- the whole Prometheus is not loading this job (typo in `job_name`,
  file not included under `scrape_config_files`).

**Confirm:** in the Prometheus UI, **Status → Targets** — the
`jump-backend-audit-metrics` job should be absent from the list
entirely (as opposed to present-but-red, which is `MetricsScrapeFailing`).

**Fix:** restore the scrape job in `prometheus/scrape.yml`, reload
Prometheus (`SIGHUP` or `POST /-/reload`), and confirm the target
re-appears under **Status → Targets** as `UP`.

### MetricsScrapeFailing

`max_over_time(up{job="jump-backend-audit-metrics"}[15m]) == 0` — the
scrape job **is** configured and Prometheus is attempting it, but every
attempt in the last 15 minutes failed (`up == 0`). The scrape job
shows up under **Status → Targets** as `DOWN` with an error. Now that
the endpoint is auth-gated, the dominant causes are:

1. **Wrong or missing `METRICS_SCRAPE_TOKEN`.** `MetricsView` returns
   **404** (not 401, by design — a public scanner must not be able to
   confirm the endpoint exists) when a non-loopback request has no
   valid bearer token. Prometheus reports the target `DOWN` with
   `server returned HTTP status 404 Not Found`.
2. **Non-loopback scraper with no token at all.** Same 404. If the
   scraper used to work via loopback and was moved to a different host,
   it is no longer treated as "inside the deployment network" and now
   needs the token.
3. **Wrong network / unreachable target.** Connection refused, DNS
   failure, or timeout — the target shows `DOWN` with a transport
   error rather than an HTTP status.

**Confirm:** in **Status → Targets**, read the `Error` column for the
`jump-backend-audit-metrics` target. A `404 Not Found` points at the
token/auth path; a connection/DNS/timeout error points at the network
path. You can reproduce from the Prometheus host:

```bash
# Expect 200 with a valid token, 404 with a bad/missing one.
curl -s -o /dev/null -w '%{http_code}\n' \
  -H "Authorization: Bearer $(cat /etc/prometheus/jump_metrics_token)" \
  https://jump-backend.internal:443/api/v1/metrics
```

#### Rotating `METRICS_SCRAPE_TOKEN`

The token is the shared secret between the backend (the
`METRICS_SCRAPE_TOKEN` env var read in Django settings) and the
scraper (the `credentials_file` referenced in
`prometheus/scrape.yml`). Both sides must agree. Rotate without a
scrape gap by adding the new value before removing the old:

1. **Generate** a new long random token, e.g.
   `openssl rand -hex 32`.
2. **Set it on the backend.** Update the `METRICS_SCRAPE_TOKEN` env
   var (via the deployment's secret store, never committed to the
   repo) and **roll the gunicorn workers** so every worker reads the
   new value. `compare_digest` only matches one token at a time, so
   during the roll there is a brief window where old and new workers
   accept different tokens — keep the roll short.
3. **Update the scraper.** Write the new token to the file Prometheus
   reads (default `/etc/prometheus/jump_metrics_token`, mode `0600`,
   owned by the Prometheus user) and reload Prometheus (`SIGHUP` or
   `POST /-/reload`). Prometheus re-reads `credentials_file` per
   scrape, so no restart is needed.
4. **Verify** the target returns to `UP` under **Status → Targets**
   and `up{job="jump-backend-audit-metrics"} == 1` again. The alert
   resolves on its own within ~15m of the first successful scrape.

#### Re-pointing the scraper

If the backend moved hosts or the scrape was aimed at the wrong
target/network:

1. Update the `targets:` entry in `prometheus/scrape.yml` to the
   backend's current internal hostname:port (it must be reachable from
   the Prometheus host and the endpoint must be fronted by a network
   ACL or scraped via loopback — see `AUDIT_METRICS.md`).
2. If the scraper now runs on the **same host** as the backend and can
   reach it on `127.0.0.1`/`::1`, it is treated as loopback and the
   token is optional; otherwise it must send `METRICS_SCRAPE_TOKEN`
   (see rotation above).
3. Reload Prometheus and confirm the target is `UP`.

If neither auth nor network explains a `MetricsScrapeFailing`, check
whether the backend itself is down (no process listening) — that is a
different incident from a misconfigured scraper, and the application
health checks should be firing alongside this alert.

#### Is this the nightly canary? (staging only)

On **staging only**, a nightly deadman canary
(`apps.common.tasks.run_metrics_scrape_canary`, Beat entry
`metrics-scrape-canary` at **05:17 UTC**) deliberately drives this
exact alert to prove the deadman still fires. For roughly the 05:17–05:45
UTC window it arms a cache-flag-gated `404` in `MetricsView` (gated on
`METRICS_SCRAPE_CANARY_ENABLED`, which **only** the staging overlay
defines), so `up{job="jump-backend-audit-metrics"} == 0` and
`MetricsScrapeFailing` fires into the drill channel, then resolves once
the canary disarms. Before treating a staging firing as a real
incident:

- **Check the clock and channel.** A `MetricsScrapeFailing` that
  appears around 05:17–05:45 UTC in the drill channel and self-resolves
  within a few minutes is almost certainly the canary.
- **Check the cache flag.** From a staging shell,
  `DJANGO_DEBUG=true python manage.py shell -c "from apps.common.scrape_canary import is_scrape_failure_armed; print(is_scrape_failure_armed())"`
  — `True` means the injection is currently armed (canary in progress).
- **Prod can never be the canary.** The base settings module never
  defines `METRICS_SCRAPE_CANARY_ENABLED`, so `MetricsView` in prod
  never reads the flag. A prod `MetricsScrapeFailing` is always real.

See [`../README.md`](../README.md) (§ *Metrics-scrape deadman canary*)
for the full design and how to pause it for planned staging downtime.

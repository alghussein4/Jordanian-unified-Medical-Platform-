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
- `prometheus/remote_write.yml` — `remote_write` block that ships
  `audit_record_failures_total` from the local Prometheus to a
  long-term metrics backend (Mimir / Thanos / Grafana Cloud / any
  Prometheus-compatible `/api/v1/write` endpoint). Local Prometheus
  retention is ~15 days by default; the audit trail needs months of
  history, so this is what gives the dashboard a 30d+ window and lets
  ops correlate audit drops with deploys weeks after the fact. Update
  `url` to the backend's write endpoint and drop the bearer token at
  `/etc/prometheus/jump_remote_write_token`. The `write_relabel_configs`
  intentionally ship only the audit counter — other metrics from the
  same scrape stay local so the long-term store's cardinality stays
  bounded.
- `prometheus/audit_alerts.yml` — `AuditRecordFailuresWarning` and
  `AuditRecordFailuresPage` alert rules, broken down by `action` and
  `entity_type`, plus the `jump-metrics-scrape` group's
  `MetricsScrapeAbsent` / `MetricsScrapeFailing` deadman rules (see
  "Metrics-scraper check-in" below). Thresholds match the guidance in
  `apps/common/AUDIT_METRICS.md`. Update the `runbook` annotation URL
  to point at your runbook before loading. Every PR that touches a
  rule file in this directory is linted in CI by
  `.github/workflows/prometheus-rules-lint.yml`, which runs
  `promtool check rules` against any file with a top-level `groups:`
  key — invalid YAML, unknown duration units, missing required alert
  fields, or unparseable PromQL fail the PR check instead of breaking
  the staging canary import at module load. Reproduce locally with
  `promtool check rules jump/backend/ops/prometheus/audit_alerts.yml`
  before pushing if you are editing alert rules.
  The same workflow also runs a second job,
  `rule-metric-names-exported`, that closes the parse-clean-but-never-
  fires gap for alert rules — the rule-file analogue of the dashboard
  `dashboard-metric-names-exported` check below, and worse than a blank
  panel because a renamed metric leaves an alert that silently never
  fires and the staging canary may not exercise every rule. It runs the
  shared checker `jump/backend/ops/check_exported_metrics.py --rules`,
  which imports `apps/common/metrics.py` against the pinned
  `prometheus-client` version, walks the `REGISTRY` to learn which metric
  family / sample names the backend actually exposes at `/api/v1/metrics`
  (deriving `_total` / `_created` / `_bucket` / `_sum` / `_count`
  suffixes from each family's type), extracts the metric-name references
  from every `expr` in every alert *and* recording rule across every
  rule file under `prometheus/`, and fails the PR if any reference is not
  in the exported set. A counter rename in `apps/common/metrics.py` that
  forgets to update a rule is caught in CI instead of going silent until
  on-call needs the alert and it isn't there. The check re-runs whenever
  `metrics.py` itself changes, not just when a rule file is touched.
  Reproduce locally with
  `python jump/backend/ops/check_exported_metrics.py --rules`.
- `grafana/audit_trail_dashboard.json` — importable Grafana dashboard
  with the `rate(audit_record_failures_total[5m])` panel on-call uses
  to confirm "normal = flat zero" at a glance, plus a 1h total and a
  per-label breakdown table. Every PR that touches a file under
  `grafana/` is linted in CI by
  `.github/workflows/grafana-dashboard-lint.yml`, which discovers
  every dashboard under `grafana/*.json`, parses each one, and feeds
  each panel target's `expr` to `promtool check rules` via a
  per-dashboard synthesized rule file — invalid JSON or unparseable
  PromQL (typo in a metric name, unbalanced parens, unknown function)
  in any dashboard fails the PR check instead of waiting for an
  operator to hit **Dashboards → Import** in Grafana. The loop is
  important: a new dashboard dropped into `grafana/` is picked up
  automatically, so the lint cannot silently skip a file someone
  forgot to wire in. Reproduce locally by running the workflow's
  `python3` step and then
  `promtool check rules /tmp/dashboard_synthetic_rules__<name>.yml`
  for the dashboard you are editing.
  Alongside the per-dashboard PromQL lint, the same workflow runs a
  `dashboard-uid-title-unique` job that compares every dashboard under
  `grafana/*.json` against each other and fails the PR when two of
  them share the same top-level `uid` or the same `title` (the error
  names both offending files). This closes a gap the per-dashboard
  parse leaves open: each dashboard parses fine in isolation, but
  Grafana keys **Dashboards → Import** by `uid` (and clashes on a
  duplicate `title`), so two files claiming the same import slot
  silently overwrite each other — on-call loses a panel with no CI
  signal. The job also requires each dashboard to carry an explicit,
  non-empty `uid` and `title` so imports update in place instead of
  creating duplicates.
  A sibling job, `dashboard-panel-gridpos-no-overlap`, catches the
  same class of foot-gun one level down — *inside* a single
  dashboard. Two panels can declare overlapping or identical
  `gridPos` rectangles (same/intersecting `x`/`y`/`w`/`h`), and each
  panel is individually valid JSON, so the per-dashboard parse never
  notices; Grafana then stacks them on top of each other and one
  panel is invisible until an operator manually drags it aside. The
  job compares every panel against the others that share its grid
  container (top-level panels against each other, and the panels
  nested under each collapsed row against each other — never across
  container levels, since a row marker and its children live in
  different coordinate spaces), treats edge-touching panels as
  adjacent rather than overlapping, and fails the PR naming both
  offending panels (`id` + title), their `gridPos`, and the
  dashboard file.
  Alongside that, the workflow runs a
  `dashboard-panel-id-refid-unique` job that closes the intra-dashboard
  analogue of the uid/title gap: within a single dashboard each panel
  `id` must be unique and each target `refId` must be unique within its
  panel. Grafana keys panels by `id` and targets by `refId` internally,
  so two panels sharing an `id` (or one panel reusing a `refId` across
  targets) silently misbehaves — colliding legend/series state, a series
  that quietly disappears, and broken transformations that reference a
  panel or target by key — with no import error to flag it. The job
  walks panels recursively (so panels nested under a row are still
  checked), requires every panel to carry an explicit `id`, and names
  the offending file plus the duplicated `id` / `refId` so the fix is
  obvious. Reproduce locally by running the workflow's `python3` step
  for that job against `jump/backend/ops/grafana/`.
  The same workflow also runs a second job,
  `dashboard-metric-names-exported`, that closes the parse-clean-but-
  "No data"-forever gap: a panel `expr` can parse fine yet reference
  a metric name (e.g. `audit_record_failures_total`) that the backend
  was refactored to rename or drop, and today that only surfaces when
  an operator opens the dashboard to a blank panel. The job runs the
  shared checker `jump/backend/ops/check_exported_metrics.py
  --dashboards` (the same script the `rule-metric-names-exported` job
  above runs with `--rules`), which imports `apps/common/metrics.py`
  against the pinned `prometheus-client` version the backend ships,
  walks the `REGISTRY` to collect the metric family / sample names the
  backend will actually expose at `/api/v1/metrics` (deriving `_total`
  / `_created` / `_bucket` / `_sum` / `_count` suffixes from each
  family's type, since labeled counters have no materialized samples
  until first observation), extracts the metric-name references from
  each panel's `expr` by stripping string literals, label selectors,
  range selectors, and aggregation modifier clauses and then filtering
  out PromQL function / aggregator / keyword tokens, and fails the PR
  if any remaining reference is not in the exported set. A counter
  rename in `apps/common/metrics.py` that forgets to update this
  dashboard is caught in CI instead of going silent until on-call
  notices. The check re-runs whenever `metrics.py` itself changes, not
  just when a dashboard is touched. Reproduce locally with
  `python jump/backend/ops/check_exported_metrics.py --dashboards`.
  The same workflow runs a further job,
  `dashboard-label-selectors-emitted`, that closes the same gap on
  the label-*selector* axis: a panel `expr` can parse fine and
  reference an exported metric yet still go "No data" forever because
  a `label="value"` matcher no longer matches anything — e.g.
  `audit_record_failures_total{service="jump-backend"}` after the
  scrape job's static label value is renamed to `service="jump_backend"`,
  or a panel hard-coding a label name nothing attaches. The job
  builds the set of label *names* the backend emits from the union of
  (counter `labelnames` introspected out of `apps/common/metrics.py`,
  the `static_configs` labels plus relabel `target_label`s and the
  implicit `job` label from `prometheus/scrape.yml`, and the per-rule
  `labels:` blocks in `prometheus/audit_alerts.yml`), extracts every
  `{label op "value"}` matcher from each panel `expr`, and fails the
  PR if a selector filters on a label name nothing emits. For the
  labels whose value set is *closed* — the scrape-job static labels,
  the implicit `job`, and the rule labels (counter labelnames and the
  relabel `instance` label have runtime-dynamic values, so only their
  names are validated) — it also checks the `=` matcher value against
  the emitted value(s), which is what catches the scrape-label value
  rename above. Because this job depends on `metrics.py`, `scrape.yml`,
  and `audit_alerts.yml`, the workflow's path filters include those
  files too, so a rename in any of them re-runs the lint on the same
  PR rather than letting the change that breaks a panel slip through.

## How to apply

1. Add `prometheus/scrape.yml` to the Prometheus server config and
   reload (`SIGHUP` or `/-/reload`).
2. Merge `prometheus/remote_write.yml` into the same Prometheus
   config (top-level `remote_write:` block). Drop the bearer token
   for the long-term backend at the path referenced by
   `credentials_file` (default `/etc/prometheus/jump_remote_write_token`)
   with mode `0600`, owned by the Prometheus user. After reload, check
   `prometheus_remote_storage_samples_total{remote_name="jump-audit-trail-longterm"}`
   is climbing and `prometheus_remote_storage_samples_failed_total`
   stays at zero.
3. Add `prometheus/audit_alerts.yml` under `rule_files:` and reload.
   Verify in the Prometheus UI that both rules are listed under
   `jump-audit-trail` and evaluating without errors.
4. In Grafana, **Dashboards → Import** and upload
   `grafana/audit_trail_dashboard.json`. Point its `datasource`
   variable at the **long-term backend** (not the local Prometheus)
   so the 30d view actually has data once local retention rolls off.

## Fire drill

The alert rules and Grafana panel above are useless if they have never
been exercised against a real failure. Re-run this drill in a non-prod
environment whenever you change the alert thresholds, the metric
labels, or the on-call routing — and at least once per quarter so the
runbook stays honest.

**Scheduling and ownership** — the drill is bound to the on-call
rotation, not to good intentions. See
[`ONCALL_HANDOVER.md`](./ONCALL_HANDOVER.md) for who owns the next
run, when it is due, and how it gets reviewed at every weekly
handover. **Results are logged in [`drill_log.md`](./drill_log.md)**
(newest entry on top, template at the top of the file). A drill that
was not logged did not happen.

### Tooling

`apps.common.management.commands.force_audit_failure` is a Django
management command that calls `apps.common.audit.record()` with a
poisoned request object, forcing the `except Exception` branch and
incrementing `audit_record_failures_total` without touching real audit
data. It refuses to run with `DEBUG=False` unless you pass
`--i-know-this-is-not-prod`, and it should **never** be run in
production — it drops audit rows by design.

### Procedure

1. Pick a non-prod deployment that is scraped by the same Prometheus
   server as prod (or a staging Prometheus loaded with
   `prometheus/audit_alerts.yml`) and whose alerts route to a drill
   channel, not the real on-call pager. Confirm the routing target
   before step 3.
2. From the backend host, drive the warning threshold first. The
   warning rule is `rate(audit_record_failures_total[5m]) > 0` for
   10m, so a slow trickle is enough:

   ```bash
   python manage.py force_audit_failure \
       --action drill.warning --entity-type DrillEntity \
       --count 24 --interval 30
   ```

   This emits one failure every 30s for ~12 minutes. Expect
   `AuditRecordFailuresWarning` to fire within ~10 minutes of the
   first failure (5m rate window + 10m `for:`). Confirm it lands in
   the drill channel and that the alert labels include
   `action="drill.warning"`, `entity_type="DrillEntity"`.
3. Then drive the page threshold. The page rule is
   `rate(audit_record_failures_total[5m]) > 0.1` for 5m, i.e. > ~30
   failures spread across a 5m window, sustained:

   ```bash
   python manage.py force_audit_failure \
       --action drill.page --entity-type DrillEntity \
       --count 120 --interval 2
   ```

   This emits one failure every 2s for ~4 minutes, holding the 5m
   rate above 0.1/s. Expect `AuditRecordFailuresPage` to fire within
   ~5 minutes of the rate crossing the threshold. Confirm severity
   `page` routes to the on-call drill target.
4. Open the **JUMP — Audit Trail Health** Grafana dashboard. The top
   "Audit record failures — rate (5m)" panel should show two distinct
   series, `drill.warning / DrillEntity` and `drill.page / DrillEntity`,
   separated in the legend and graph. The "Failures by (action,
   entity_type) — last 15m" table should list both rows with their
   increase counts. If the panel does not break down by label,
   re-check the `sum by (action, entity_type)` clause in the panel
   query and the alert rules — that grouping is what lets on-call
   tell a single-entity regression from a database-wide outage.
5. Let the metric drain. The `_total` counter is monotonic, so the
   `rate()` will fall back to zero on its own after 5m of no new
   failures and the alerts will resolve. Confirm the resolve
   notification also lands in the drill channel.
6. File the drill result (date, who ran it, which alerts fired, time
   from first failure to alert, anything that surprised you) in the
   on-call log. If anything did not behave as documented above, fix
   the rule / panel / routing before the next prod incident does it
   for you.

## Staging canary

The quarterly drill catches routing, dashboard, resolve behaviour,
and human muscle memory. It does **not** catch silent threshold
drift — e.g. someone bumps `> 0` to `> 0.5` in a refactor and the
warning rule never fires again, or someone bumps the page rule's
`for: 5m` to `for: 25m` and the on-call alert silently stops
catching fast-burn audit failures. To close that gap without waiting
up to a quarter, run two nightly canaries in **staging only** that
drive each threshold and assert the corresponding alert fires within
the documented window.

The canaries are Celery Beat entries (staging settings only — never
register them in prod settings, the command drops audit rows):

```python
# jump/settings_staging.py
from celery.schedules import crontab

CELERY_BEAT_SCHEDULE = {
    **CELERY_BEAT_SCHEDULE,
    "audit-alert-canary": {
        "task": "apps.common.tasks.run_audit_alert_canary",
        # 03:17 nightly — off-hours, off the top of the hour to
        # avoid colliding with other scheduled jobs.
        "schedule": crontab(hour=3, minute=17),
    },
    "audit-alert-page-canary": {
        "task": "apps.common.tasks.run_audit_alert_page_canary",
        # 04:17 nightly — staggered an hour after the warning
        # canary so the two runs don't overlap their emission /
        # poll windows.
        "schedule": crontab(hour=4, minute=17),
    },
    # Routing regression checks — each runs ~2h before its
    # corresponding canary so a route refactor that dropped the
    # action=~"canary\..*" carve-out is surfaced in the drill
    # channel with lead time to fix it before the canary itself
    # runs. See "Automated routing regression check" below.
    "audit-warning-canary-routing-check": {
        "task": "apps.common.tasks.check_audit_warning_canary_routing",
        # 01:17 UTC — ~2h before the warning canary's 03:17 run.
        "schedule": crontab(hour=1, minute=17),
    },
    "audit-page-canary-routing-check": {
        "task": "apps.common.tasks.check_audit_page_canary_routing",
        # 02:17 UTC — ~2h before the page canary's 04:17 run.
        "schedule": crontab(hour=2, minute=17),
    },
}
```

### Derived emission cadence

Both canaries' emission intervals (the `--interval` they pass to
`force_audit_failure`) are **not hand-tuned** — they are derived at
module-load time from the matching rule in
`prometheus/audit_alerts.yml` by
[`apps.common.tasks._derive_interval_seconds`][derive] so that a
rule retune (e.g. bumping the page threshold from `0.1` to `1.0`)
automatically flows through to a still-safe canary cadence. On-call
should be able to predict the new cadence from the rule alone,
without reading the Python.

The derivation:

- The rule fires when
  `rate(audit_record_failures_total[rate_window]) > threshold`.
- Evenly-spaced emissions at interval `I` produce a steady-state
  rate of `1/I` events per second through `rate()`.
- To clear the threshold with headroom, we require
  `1/I > threshold * safety_factor`, i.e.
  `I < 1 / (threshold * safety_factor)`, then floor to the largest
  integer interval that still satisfies the inequality.
- `safety_factor` is **5x** (`_EMISSION_SAFETY_FACTOR`): the rate
  has to climb fast enough that the `for:` countdown starts
  promptly even while the rate window is still filling, not only
  once it is fully saturated.
- Edge cases: if `threshold == 0` (today's warning rule), any
  positive emission rate clears it, so the interval falls back to
  the rate-window cap. The interval is also capped at
  `rate_window_seconds // 10` so the window always sees at least
  ~10 samples and the steady-state assumption survives a missed
  tick.

**Worked example — page rule, today.** With
`rate(audit_record_failures_total[5m]) > 0.1`:

- `threshold = 0.1`, `rate_window_seconds = 300`, `safety_factor = 5`.
- Required steady-state rate: `0.1 * 5 = 0.5` events/second.
- `I < 1 / 0.5 = 2.0` seconds → `floor` → **`I = 2s`**.
- Sample-count cap: `300 // 10 = 30s`, not binding.
- The page canary emits every 2s (matches today's `--interval 2`).

To predict the cadence after a retune, plug the new threshold and
rate window into the same arithmetic. A few illustrative cases:

| Rule change                          | Derived `I` |
| ------------------------------------ | ----------- |
| `> 0.1` for `[5m]`  (today's page)   | `2s`        |
| `> 1.0` for `[5m]`                   | `1s` (floor of `1 / 5 = 0.2`, raised to the 1s minimum) |
| `> 0.02` for `[5m]`                  | `10s` (floor of `1 / 0.1`) |
| `> 0.01` for `[5m]`                  | `20s` (floor of `1 / 0.05`) |
| `> 0` (warning rule today)           | `30s` (rate-window cap, `300 // 10`) |

If the predicted interval changes, expect the canary's `--count`
to scale with it too — the canary holds emissions for long enough
to cover `rate_window + for + appear safety`, so the same retune
that changes `I` will also change how many ticks are needed to
keep the rate above the threshold through the `for:` window.

[derive]: ../apps/common/tasks.py

### Warning canary — `run_audit_alert_canary`

Wraps `force_audit_failure` with the warning-variant arguments
(`--count 24 --interval 30`, mirroring the fire-drill procedure)
and then polls the Alertmanager API for an active
`AuditRecordFailuresWarning` alert with `action="canary.warning"`.
Pass criteria:

- Alert appears in Alertmanager within **15 minutes** of the first
  failure (5m rate window + 10m `for:`, plus 0–30s evaluation
  jitter).
- Alert payload labels include `action="canary.warning"`,
  `entity_type="CanaryEntity"`, `severity="warning"`.
- Alert resolves within **10 minutes** of the last failure (5m rate
  window draining + evaluation jitter).

### Page canary — `run_audit_alert_page_canary`

The page rule (`rate > 0.1` for 5m, `severity="page"`) is the alert
ops most needs to trust, and it has the same silent threshold-drift
risk as the warning rule. The page canary wraps `force_audit_failure`
with the page-variant arguments (`--count 120 --interval 2`,
mirroring the fire-drill procedure) and polls for an active
`AuditRecordFailuresPage` alert with `action="canary.page"`. Pass
criteria:

- Alert appears in Alertmanager within **15 minutes** of the first
  failure (rate climbs past 0.1/s within ~1 min + 5m `for:` + rate
  window settling + evaluation jitter; budgeted to match the warning
  canary so a real `for: 25m` regression cannot slip past).
- Alert payload labels include `action="canary.page"`,
  `entity_type="CanaryEntity"`, `severity="page"`.
- Alert resolves within **10 minutes** of the last failure.

### Routing verification — required before enabling the page canary

The page canary deliberately drives a `severity="page"` alert, which
in prod routes to the real on-call rotation. **Before** the
`audit-alert-page-canary` Beat entry goes live on any staging
Alertmanager, verify routing for `action="canary.page"` lands in the
drill channel and **NOT** the real pager:

1. In the staging Alertmanager UI, use
   **Status → Routing tree → "test matching tree"** and submit the
   labels the canary will emit:
   `alertname=AuditRecordFailuresPage`, `severity=page`,
   `action=canary.page`, `entity_type=CanaryEntity`,
   `service=jump-backend`, `component=audit-trail`. Confirm the
   matched receiver is the drill-channel webhook, not the on-call
   pager integration. If staging shares routing config with prod,
   add a route that matches `action=~"canary\\..*"` and points at
   the drill receiver above any `severity=page` → pager route.
2. Trigger the canary once manually before enabling the Beat entry
   (`celery -A jump call apps.common.tasks.run_audit_alert_page_canary`
   from a staging shell) and watch the drill channel for the alert
   firing + resolving. If the real pager fires, **stop** — the
   routing fix above is incomplete; remove the page Beat entry until
   it lands only in the drill channel.
3. Log the verification (date, who ran it, matched receiver name) in
   [`drill_log.md`](./drill_log.md) under a
   `page-canary routing verified` entry, then enable the Beat
   entry. Re-verify after any staging Alertmanager route change.

#### Automated routing regression check

Step 1's manual verification is one-shot. To catch a later staging
Alertmanager route refactor that silently drops the
`action=~"canary\..*"` carve-out — which would otherwise start paging
the real on-call rotation at 04:17 UTC the next night, or send the
warning canary's appear-phase poll chasing the rule file when the
real change was in routing — two Beat entries run the routing
checks on their own schedule (registered in
`jump/settings_staging.py`):

- `audit-warning-canary-routing-check` →
  `apps.common.tasks.check_audit_warning_canary_routing` at
  **01:17 UTC**, ~2h before the warning canary's 03:17 UTC run.
  Asserts the receiver for the warning canary's label set
  (`AuditRecordFailuresWarning`, `action="canary.warning"`,
  `severity="warning"`).
- `audit-page-canary-routing-check` →
  `apps.common.tasks.check_audit_page_canary_routing` at
  **02:17 UTC**, ~2h before the page canary's 04:17 UTC run.
  Asserts the receiver for the page canary's label set (the one
  that, if mis-routed, would page the real on-call rotation).

Both checks share the same shape:

- Fetches the staging Alertmanager's currently-loaded config from
  `GET /api/v2/status` (`config.original`) — asserting against what
  staging is *actually running*, not a repo snapshot.
- Resolves the receiver(s) Alertmanager would dispatch to for that
  canary's label set (the page check uses
  `alertname=AuditRecordFailuresPage`, `severity=page`,
  `action=canary.page`, `entity_type=CanaryEntity`,
  `service=jump-backend`, `component=audit-trail`; the warning
  check uses the matching `AuditRecordFailuresWarning` /
  `severity=warning` / `action=canary.warning` set).
- Posts to the drill webhook if the resolved receiver is anything
  other than `STAGING_DRILL_RECEIVER`. The 01:17 / 02:17 UTC slots
  give the on-call lead ~2h to fix routing before the corresponding
  canary actually runs.

They are intentionally **separate** Beat entries from the canaries
themselves, so a routing regression is still caught even when a
canary is paused for planned Alertmanager maintenance (see
"Silencing the canary for planned staging Alertmanager downtime"
below — pausing the canary does NOT pause these checks).

##### Routing-check heartbeat watchdog

The two routing checks above only protect against silent route-
config drift if they actually run. If Celery Beat is stopped, the
staging settings module fails to load (import error, missing env),
or the task raises before reaching its drill-channel post, the
routing check goes silent and the canary's misreport becomes the
only signal again — defeating the lead-time-before-canary design.

To close that gap each routing-check task records a per-action
last-success timestamp in the shared Django cache on its `ok`
return only (failure returns are NOT stamped — they have already
posted to the drill channel via the routing-failure path), and a
separate watchdog Beat entry runs hourly and posts to the drill
channel when either check has gone silent:

- `audit-canary-routing-check-heartbeat` →
  `apps.common.tasks.check_canary_routing_check_heartbeat` at
  **:37 of every hour**.
- Reads the `audit_canary_routing_check:last_success:<action>`
  cache entry for each of `canary.warning` and `canary.page`.
- Posts a distinct **"Staging routing-check HEARTBEAT MISSED"**
  message to the drill channel for any check whose last success is
  older than `STAGING_CANARY_ROUTING_CHECK_MAX_AGE_SECONDS`
  (default `26 * 60 * 60` = 26h). The window is the daily
  cadence (24h) plus ~2h of grace so normal scheduling jitter does
  not page; override the setting if either routing check's cadence
  is changed.
- The watchdog never alerts on a check that has just gone live —
  it alerts when the last *recorded* success is too old, including
  the "never recorded" case where the check has never run since
  the cache entry was created.
- Per-check throttle: posts are throttled via
  `audit_canary_routing_check:heartbeat_throttle:<action>` with
  TTL == max-age, so a multi-day silence produces at most one
  drill-channel post per check per window instead of one per
  hourly watchdog run. A successful run of the routing check
  clears its throttle, so a re-outage after recovery alerts
  promptly rather than being suppressed by a stale throttle.
- The watchdog is intentionally **separate** from the routing
  checks themselves and from the Alertmanager probe: a watchdog
  that lives inside the thing it watches cannot detect the thing
  being dead. If both routing-check Beat entries are paused for
  planned maintenance, pause this watchdog alongside them (and log
  it in [`drill_log.md`](./drill_log.md) under a
  `routing-check heartbeat paused for maintenance` entry) or
  expect a heartbeat-missed post in the drill channel ~26h into
  the window.
- The message is worded distinctly from the routing-failure,
  canary, and Alertmanager-probe messages so on-call can tell at a
  glance that the *check itself* went silent — a different failure
  mode from "check ran and the route was wrong" or "Alertmanager
  is unreachable". On a drill-webhook delivery failure the
  watchdog bumps the same `audit_canary_webhook_failures_total`
  counter the routing-failure path uses, so a correlated "Beat is
  dead AND drill webhook is broken" outage still leaves a
  Prometheus-scraped trail.

###### Watchdog's own liveness signal

The watchdog closes the "routing check went silent" gap, but the
watchdog is itself just another Beat entry. If Celery Beat stops,
the staging settings module fails to load, or
`check_canary_routing_check_heartbeat` raises before it reaches its
drill-channel post, the *watchdog* goes silent — and at that point
the routing checks are unmonitored again with no signal at all
(the watchdog's drill-channel post is gated on the watchdog
actually running). The watchdog's own drill-channel post cannot
detect this for the same reason the routing checks couldn't detect
their own silence: a check that lives inside the thing it watches
cannot tell you the thing is dead.

The external signal is a Prometheus counter, scraped on the same
`/api/v1/metrics` endpoint that already carries
`audit_record_failures_total`:

- `routing_check_heartbeat_watchdog_runs_total` — incremented
  **once per watchdog invocation**, as the first statement inside
  the task body, *before* any cache lookup or settings read that
  might raise. A mid-task exception therefore still leaves a
  check-in trail; only "the task body did not run at all" (Beat
  down, settings import failure, task raised at decoration time)
  silences the counter.
- The Prometheus alert
  [`RoutingCheckHeartbeatWatchdogAbsent`](./prometheus/audit_alerts.yml)
  fires when `absent(routing_check_heartbeat_watchdog_runs_total)`
  is true or when `increase(...[3h]) == 0`. 3h is ~3x the hourly
  Beat cadence (`:37` of every hour), so a single scrape blip or a
  one-off missed run does not page; ~2 consecutive missed runs do.
- Routes to the drill channel (same `severity: warning` /
  `component: audit-trail` labels as the canary alerts) — a dead
  watchdog is a drill-grade event, not a real on-call page.
- On-call response steps (likely causes in priority order, commands
  to confirm each one) live in
  [`runbooks/audit-trail-failures.md`](./runbooks/audit-trail-failures.md#routing-check-heartbeat-watchdog-absent),
  which is the URL the alert's `runbook` annotation points at.

This is a **different** liveness signal from the routing-check
liveness signal documented above:

| Signal | What it proves is alive | Failure surface |
| --- | --- | --- |
| `audit_canary_routing_check:last_success:<action>` cache entry, polled by the watchdog | The routing check task itself ran successfully | Drill-channel post by the watchdog |
| `routing_check_heartbeat_watchdog_runs_total` Prometheus counter, polled by Prometheus | The watchdog task itself ran at all | Prometheus `absent()` alert → drill channel |

Pairing the two means a silent failure has to take down *both*
Celery Beat AND the Prometheus scrape of the Django metrics
endpoint before the routing checks become unmonitored without any
signal — which is the same correlated-outage bar the metrics
scraper's own check-in alert sets.

Set `STAGING_DRILL_RECEIVER` in the staging environment to the
Alertmanager `receivers[].name` entry that fronts the drill-channel
webhook (the same receiver the manual `test matching tree` step
above confirms). Without it the check fails closed and posts to the
drill channel.

### Metrics-scrape deadman canary — `run_metrics_scrape_canary`

The two canaries above prove the *audit-emission* alerts
(`AuditRecordFailuresWarning` / `AuditRecordFailuresPage`) fire. They
all assume Prometheus is actually scraping `/api/v1/metrics` — if the
scrape itself silently breaks, every audit alert turns into "no data"
and a real audit-trail outage goes unseen. `MetricsScrapeFailing`
(`max_over_time(up{job="jump-backend-audit-metrics"}[15m]) == 0`,
`severity="warning"`) is the deadman for exactly that. This canary
proves the deadman still fires.

It works by deliberately failing the staging scrape:

1. **Pre-arm health check** — if `STAGING_PROMETHEUS_URL` is set, it
   first confirms `up{job="jump-backend-audit-metrics"} == 1`. If the
   target is already down, a real scrape outage may be in progress, so
   it refuses to arm (firing would corrupt the attribution) and posts a
   fail-fast message naming the job. Skipped when the URL is unset.
2. **Arm the failure injection** — sets a short-lived flag in the
   shared cache. While that flag is armed AND
   `METRICS_SCRAPE_CANARY_ENABLED` is true, `MetricsView` returns the
   same `404` a bad `METRICS_SCRAPE_TOKEN` produces, so Prometheus sees
   `up == 0`. The flag carries a bounded TTL (appear deadline + buffer)
   so a hard crash mid-run self-heals; the task also disarms in a
   `finally` so any normal exit restores the scrape immediately. See
   [`apps/common/scrape_canary.py`](../apps/common/scrape_canary.py).
3. **Assert it fires** — polls Alertmanager for an active
   `MetricsScrapeFailing` and checks `severity="warning"`.
4. **Restore the scrape and assert it resolves** — disarms, then polls
   until the alert clears (the next successful scrape sets `up == 1`).

Pass criteria:

- Alert appears within **~20 minutes** of arming (the 15m
  `max_over_time` window must age out the last good sample, plus
  Prometheus' 30s eval cadence + a scrape interval of jitter). The
  exact budget is mirrored from the rule's window + `for:` so a rule
  retune flows through automatically — `MetricsScrapeRuleConformanceTests`
  guards the arithmetic.
- Alert payload label `severity="warning"`.
- Alert resolves within **5 minutes** of the scrape being restored.

**Why no routing carve-out is needed (unlike the page canary):**
`MetricsScrapeFailing` is `severity="warning"`, which routes to the
drill channel the same way the audit warning alert does — it never
touches the on-call pager — so arming it carries no paging risk and
needs no `action`-label route. The failure injection is the only
sensitive part, and it is gated behind `METRICS_SCRAPE_CANARY_ENABLED`
(defaulted on only in the staging overlay; the base settings module
never defines it, so prod `MetricsView` never even reads the cache
flag).

**Scheduling:** the `metrics-scrape-canary` Beat entry runs at
**05:17 UTC**, an hour after the page canary's 04:17 run. While it runs
it deliberately **blinds the staging audit scrape** for the window —
that is the point, and the deadman firing announces it — so it must not
overlap the audit canaries, whose emission assertions would be
invalidated by a blinded scrape. To pause it, comment out the Beat
entry; do **not** merely unset `METRICS_SCRAPE_CANARY_ENABLED`, because
a scheduled run with the injection disabled fails loudly to the drill
channel by design (so a half-configured deployment is never silently a
no-op).

A failure here is logged as a `canary failure follow-up` entry in
[`drill_log.md`](./drill_log.md), same as the audit canaries.

### Failure handling (both canaries)

If any assertion fails the task posts to the on-call drill channel
webhook (not the real pager — this is staging) with the failing
assertion and a link to the staging Alertmanager. A canary failure
is a "run the full drill before the next prod deploy of alert
config" trigger, and the post is logged as a
`canary failure follow-up` entry in
[`drill_log.md`](./drill_log.md).

Use `action="canary.warning"` / `action="canary.page"` with
`entity_type="CanaryEntity"` (not the `drill.*` labels) so canary
noise is trivially filterable out of the dashboard and the drill
log.

### Silencing the canary for planned staging Alertmanager downtime

The canary asserts an Alertmanager round-trip, so any planned staging
Alertmanager outage (upgrade, config migration, network maintenance)
will cause the nightly `apps.common.tasks.run_audit_alert_canary` task
to post a "did not appear in Alertmanager within 15 minutes" failure
to the drill channel. To suppress that during a planned window:

1. **Preferred — silence in Alertmanager itself.** Create a silence
   matching `alertname="AuditRecordFailuresWarning"` AND
   `action="canary.warning"` covering the maintenance window. The
   canary task polls Alertmanager with `silenced=false`, so a silenced
   alert is still treated as "did not fire" — meaning a silence in
   Alertmanager alone is **not enough**. Pair it with step 2.
2. **Pause the Beat entry.** In the staging Celery Beat instance,
   either comment out the `"audit-alert-canary"` entry in
   `jump/settings_staging.py` and redeploy Beat, or stop the staging
   Beat workflow for the duration of the window. Restore both
   immediately after maintenance ends and confirm the next nightly
   run passes — a canary that is silenced and then forgotten is the
   exact silent-threshold-drift failure mode this canary exists to
   prevent. Log the pause + restore in
   [`drill_log.md`](./drill_log.md) under a
   `canary silenced for maintenance` entry.

### Staging Alertmanager uptime probe

The two nightly canaries and the routing check above all assume the
staging Alertmanager is reachable on the schedule they run. If staging
Alertmanager itself goes silent for days (network change, cert expiry,
upgrade gone wrong) all three of them fail closed to the drill channel
with their own messages — which is correct, but indistinguishable from
a real alert-rule / routing regression and produces up to three
duplicated drill-channel posts per night for one root cause. The drill
channel also can't tell you anything if the drill webhook itself is
the broken piece.

To close that gap, `apps.common.tasks.probe_staging_alertmanager` runs
on its own Beat schedule every **15 minutes** (registered in
`jump/settings_staging.py` as `staging-alertmanager-probe`,
independent of the canary and the routing-check entries on purpose):

- Probes `GET /api/v2/status` on the staging Alertmanager and treats
  any non-2xx, network error, non-JSON response, or response missing
  the `config` block as a failure. A half-up Alertmanager is NOT
  considered healthy.
- Tracks consecutive failures in the shared Django cache (Redis), so
  the streak survives Celery worker restarts.
- After `STAGING_ALERTMANAGER_PROBE_FAILURE_THRESHOLD` consecutive
  failures (default `3` → ~45 minutes of sustained outage at the
  15-minute cadence) posts a distinct **"Staging Alertmanager
  dependency UNAVAILABLE"** message to the drill channel — worded
  differently from the canary / routing-check failure messages so on-
  call can tell at a glance which of "Alertmanager is down" vs.
  "Alertmanager is up but routing regressed" vs. "rule fired late" is
  happening.
- Re-posts every additional `STAGING_ALERTMANAGER_PROBE_FAILURE_THRESHOLD`
  consecutive failures (so a multi-day outage produces a steady low-
  volume signal — at threshold=3 / cadence=15m, one post per ~45m of
  continued outage) and resets the streak on the first successful
  probe.
- On the first successful probe after a streak that **had already
  crossed the threshold**, posts a distinct **"Staging Alertmanager
  dependency RECOVERED (was down for ~X minutes)"** message that closes
  the loop on the earlier UNAVAILABLE post — so on-call does not have to
  infer recovery from the absence of new failure posts across a shift
  handover. The outage length is estimated as `streak × cadence`
  (`STAGING_ALERTMANAGER_PROBE_CADENCE_SECONDS`, default 15m, which MUST
  match the Beat schedule). A streak that never crossed the threshold (a
  single transient blip that never posted) still recovers **silently** —
  no recovery post, no on-call noise.
- Bumps `staging_alertmanager_probe_webhook_failures_total` on
  drill-channel POST errors so the worst-case correlated outage
  (Alertmanager down AND drill webhook broken) still leaves a
  Prometheus-scraped trail. This is the case where the drill webhook
  is the broken piece — the probe still records the streak even if
  it can't post.

Override `STAGING_ALERTMANAGER_PROBE_FAILURE_THRESHOLD` in the staging
environment to tune the noise/latency tradeoff. Pausing the canary
Beat entries for planned maintenance does NOT pause this probe — that
is the point. To suppress the probe during a known maintenance window,
either pause its Beat entry alongside the canary entries (and log it
in `drill_log.md` under a `probe paused for maintenance` entry) or
raise the threshold for the duration of the window.

## Metrics-scraper check-in

The canary, routing checks, watchdog, and Alertmanager probe above all
assume the audit counters are actually reaching Prometheus. But the
audit alert rules (`AuditRecordFailuresWarning` /
`AuditRecordFailuresPage`) evaluate against
`audit_record_failures_total`, which only exists in Prometheus while
`/api/v1/metrics` is being scraped successfully. Now that the endpoint
is auth-gated (see `AUDIT_METRICS.md`), a misconfigured scraper — wrong
`METRICS_SCRAPE_TOKEN`, or pointed at the wrong network — stops pulling
counters **silently**: the audit alerts go to "no data" (which renders
as not-firing) and on-call sees green while the audit trail could be
dropping rows unseen.

The `jump-metrics-scrape` group in `prometheus/audit_alerts.yml` is a
deadman on the scrape itself. Both rules fire on Prometheus's synthetic
`up{job="jump-backend-audit-metrics"}` series and both mean "no
successful scrape of `/api/v1/metrics` in 15 minutes" (15m = 30× the
30s `scrape_interval`, so transient blips do not fire). They split the
two failure shapes the auth gate introduced:

- `MetricsScrapeAbsent` — `absent(up{...})`. Prometheus emits no `up`
  series for the job at all: it is not even attempting the scrape (job
  removed from config, empty target list, scrape config failed to
  load). **No scrapes at all.**
- `MetricsScrapeFailing` — `max_over_time(up{...}[15m]) == 0`. The job
  is configured and Prometheus is attempting the scrape, but every
  attempt fails. Post-auth-gate the dominant cause is the endpoint
  returning **404** for a wrong/missing `METRICS_SCRAPE_TOKEN` (or a
  non-loopback scraper with no token — `MetricsView` returns 404 not
  401 by design), with a wrong-network scraper's connection / DNS /
  timeout error as the other shape. **Scrapes happening but rejected.**

Both are `severity: warning` (a blind scraper is an ops-visible
degradation, not itself a hospital-grade page) and route the same way
as the audit alerts (`component: audit-trail`). On-call response —
including how to **rotate `METRICS_SCRAPE_TOKEN`** without a scrape gap
and how to **re-point the scraper** — lives in
[`runbooks/audit-trail-failures.md`](./runbooks/audit-trail-failures.md#metrics-scraper-not-checking-in),
which the alerts' `runbook` annotations point at.

The deadman rules only tell ops the scraper **went silent** — when the
scrape recovers they simply stop firing, so on-call is left to infer
from the absence of a new page that counters are flowing again. To close
that loop the same way the Alertmanager and Prometheus uptime probes do
for their dependencies, `apps.common.tasks.probe_staging_metrics_scraper`
runs on its own Beat schedule every **5 minutes** (registered in
`jump/settings_staging.py` as `staging-metrics-scraper-probe`,
independent of the Prometheus probe and the canaries on purpose — a
healthy Prometheus can still be failing to scrape `/api/v1/metrics`):

- Queries `max_over_time(up{job="jump-backend-audit-metrics"}[15m])`
  against `STAGING_PROMETHEUS_URL` (the job and lookback are overridable
  via `STAGING_METRICS_SCRAPE_JOB` /
  `STAGING_METRICS_SCRAPER_PROBE_LOOKBACK_SECONDS`; the 15m default
  matches the deadman window). At least one `up==1` in the window is a
  **check-in**; an empty result (absent shape) or all-zero (failing
  shape) is a **missed check-in**, and an unreachable Prometheus / unset
  URL is treated as a miss too — without Prometheus the probe cannot
  prove the scraper checked in.
- Tracks consecutive missed check-ins in the shared Django cache (Redis)
  so the streak survives Celery worker restarts.
- After `STAGING_METRICS_SCRAPER_PROBE_FAILURE_THRESHOLD` consecutive
  misses (default `3` → ~15 minutes of silence at the 5-minute cadence)
  posts a distinct **"Staging metrics scraper MISSED CHECK-IN"** message
  to the drill channel, then re-posts every additional threshold-worth of
  misses (bounded volume during a multi-day outage).
- On the first successful check-in after a streak that **crossed the
  threshold**, posts a distinct **"Staging metrics scraper check-ins
  RESUMED (was silent for ~X)"** message — the close-the-loop signal the
  deadman rules cannot send, with the silent-window length derived from
  streak × cadence (`STAGING_METRICS_SCRAPER_PROBE_CADENCE_SECONDS`, kept
  in sync with the Beat schedule). A streak that **never** crossed the
  threshold (a transient scrape blip) resets silently — no on-call noise.
- Bumps `staging_metrics_scraper_probe_webhook_failures_total` on
  drill-channel POST errors — the breadcrumb a remote-write / federated
  store can still surface for the correlated "scraper silent AND drill
  webhook broken" outage.

Override `STAGING_METRICS_SCRAPER_PROBE_FAILURE_THRESHOLD` to tune the
noise/latency tradeoff; as with the other probes, pausing the canary
Beat entries does NOT pause this probe.

### Staging Prometheus uptime probe

The nightly canary's "scrape target down" pre-check
(`_check_scrape_target_health`) proves Prometheus is *scraping the
metrics endpoint* — but it only runs at the canary cadence (nightly).
If staging Prometheus **itself** (the server, not the scrape target)
goes down between canary runs, nothing notices until the next
03:17 / 04:17 UTC run, up to 24 hours later. That gap is especially
dangerous because a dead Prometheus silences the *entire*
scrape-based escalation stack at once: every counter the alert rules
depend on (`audit_record_failures_total`, the
`*_webhook_failures_total` fallbacks, the
`routing_check_heartbeat_watchdog_runs_total` liveness counter) stops
being collected, so a real audit-alert or canary regression during
that window would not page.

To close that gap, `apps.common.tasks.probe_staging_prometheus` runs
on its own Beat schedule every **5 minutes** (registered in
`jump/settings_staging.py` as `staging-prometheus-probe`, independent
of the Alertmanager probe and the canaries on purpose):

- Runs three escalating checks against the staging Prometheus
  (`STAGING_PROMETHEUS_URL`, the same base URL the canary's
  scrape-target check uses), each naming a **distinct symptom** so the
  escalation points ops at the actual problem:
  1. `GET /-/healthy` — the Prometheus *process* is alive enough to
     serve HTTP (distinct from the canary's `up{job=...}` query, which
     proves the *target* is being scraped). A network error / non-2xx
     here means Prometheus is unreachable or crashed.
  2. `GET /-/ready` — Prometheus is ready to serve traffic. A failure
     here while `/-/healthy` passes means Prometheus is up but **NOT
     READY** (typically WAL replay or a long compaction), during which
     rule evaluation is suspended — the alerting stack is blind even
     though the process is up.
  3. `GET /api/v1/query?query=vector(1)` returning a `success` status —
     the **query engine / TSDB** can actually answer queries. A
     Prometheus that passes both health endpoints but errors on a
     trivial query (wedged TSDB, corrupt block) evaluates no rules
     either. The required 3 consecutive failures (~15 min) keep a brief
     startup WAL replay from tripping the probe while still catching a
     stuck one.
- Tracks consecutive failures in the shared Django cache (Redis), so
  the streak survives Celery worker restarts.
- After `STAGING_PROMETHEUS_PROBE_FAILURE_THRESHOLD` consecutive
  failures (default `3` → ~15 minutes of sustained outage at the
  5-minute cadence) posts a distinct **"Staging Prometheus dependency
  UNAVAILABLE"** message to the drill channel — worded differently
  from the Alertmanager-probe / canary / routing-check messages so
  on-call can tell "Prometheus is down" apart from "Alertmanager is
  down" / "rule fired late" / "routing regressed".
- Re-posts every additional `STAGING_PROMETHEUS_PROBE_FAILURE_THRESHOLD`
  consecutive failures (bounded volume during a multi-day outage) and
  resets the streak on the first successful probe.
- Bumps `staging_prometheus_probe_webhook_failures_total` on
  drill-channel POST errors. Note this counter is scraped *by
  Prometheus*, so during a real Prometheus outage it is only useful to
  a remote-write / federated long-term store — the breadcrumb for the
  worst-case correlated "Prometheus down AND drill webhook broken"
  outage.

Override `STAGING_PROMETHEUS_PROBE_FAILURE_THRESHOLD` in the staging
environment to tune the noise/latency tradeoff. As with the
Alertmanager probe, pausing the canary Beat entries does NOT pause
this probe; suppress it during a known maintenance window by pausing
its Beat entry (log it in `drill_log.md`) or raising the threshold.

## Auth note

`/api/v1/metrics` requires a bearer `METRICS_SCRAPE_TOKEN` for any
non-loopback client (see `AUDIT_METRICS.md` for the full access model).
Make sure the scrape target is reachable only from inside the
deployment network, or front it with a network ACL.

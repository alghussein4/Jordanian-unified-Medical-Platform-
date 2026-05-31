# Audit-alert drill log

Newest entry on top. One entry per drill run, whether it succeeded
or failed. See [`ONCALL_HANDOVER.md`](./ONCALL_HANDOVER.md) for who
owns the next drill and when it is due.

This file is the single source of truth for "when did we last prove
the `audit_record_failures_total` alert chain works end-to-end."
Empty log == never drilled. A drill older than 90 days at handover
is the incoming primary's responsibility to re-run that week.

## Entry template

Copy this block to the top of the log when running a drill. Fill in
every field; "n/a" is fine, blank is not.

```markdown
### YYYY-MM-DD — <runner handle> — <environment>

- **Trigger:** quarterly | threshold change | label change | routing change | canary failure follow-up
- **Warning alert:** fired at HH:MM (T+Xm from first failure) in <channel> | did not fire
- **Page alert:** fired at HH:MM (T+Xm from first failure) in <channel> | did not fire
- **Resolve notifications:** received in <channel> at HH:MM | not received
- **Grafana panel:** broke down by (action, entity_type) as documented | did not
- **Labels on alert payload:** action=..., entity_type=...
- **Surprises / deviations:**
  - ...
- **Follow-ups opened:** <issue links, or "none">
- **Result:** PASS | FAIL
```

### Metrics-scrape deadman canary entry pattern

The nightly `metrics-scrape-canary` (see
[`README.md`](./README.md) § *Metrics-scrape deadman canary*) only
writes here when it **fails** — a passing run is silent. Copy this
block on a `canary failure follow-up` for `MetricsScrapeFailing`:

```markdown
### YYYY-MM-DD — metrics-scrape-canary (automated) — staging

- **Trigger:** canary failure follow-up
- **Canary:** run_metrics_scrape_canary (MetricsScrapeFailing deadman)
- **Phase that failed:** pre-arm health check | appear (did not fire within ~20m) | labels | resolve (did not clear within ~5m) | misconfigured (METRICS_SCRAPE_CANARY_ENABLED unset / URL missing)
- **Scrape job:** jump-backend-audit-metrics
- **Labels on alert payload:** severity=... (expected severity=warning)
- **Drill channel post:** received at HH:MM UTC | not received
- **Scrape restored:** disarmed + up==1 confirmed at HH:MM UTC | NOT restored — investigate now
- **Surprises / deviations:**
  - ...
- **Follow-ups opened:** <issue links, or "none">
- **Result:** FAIL
```

If the failure phase is **resolve** or **scrape not restored**, treat
it as an active incident: the staging audit scrape may still be blinded
by an armed injection. Confirm it is disarmed (see the runbook's *Is
this the nightly canary?* check) before standing down.

## Entries

_No drills recorded yet. First drill is due before the next on-call
handover — see `ONCALL_HANDOVER.md`._

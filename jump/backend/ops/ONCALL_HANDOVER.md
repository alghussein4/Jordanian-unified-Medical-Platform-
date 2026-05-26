# On-call handover checklist

The on-call rotation for `jump-backend` rotates **weekly on Monday at
10:00 local time**. The outgoing primary walks the incoming primary
through this checklist before handing off the pager. Anything not
checked here is the new primary's problem the moment the handover
call ends, so do not skip steps.

## Every handover (weekly)

- [ ] Confirm the incoming primary can reach the drill alert channel
      and the real on-call pager, and is listed in the current
      PagerDuty / Opsgenie schedule.
- [ ] Review open alerts and silences in Alertmanager. Hand off any
      active silence with its expiry and the reason it was set.
- [ ] Review the last entry in [`drill_log.md`](./drill_log.md). If the
      most recent successful audit-alert drill is **older than 90
      days**, the incoming primary owns running it this week (see
      below) — do not roll it forward another handover.
- [ ] Skim the **JUMP — Audit Trail Health** Grafana dashboard. The
      5m-rate panel should be flat zero. If it is not, that is the
      handover's first incident.

## Quarterly: audit-alert fire drill

The full drill procedure lives in [`README.md`](./README.md) under
**Fire drill**. It is owned by the on-call rotation, not by a
specific person, and runs **at least once per quarter** (Jan / Apr /
Jul / Oct). Whoever holds the pager during the first handover of the
quarter is the default owner; trading is fine, recording the trade
in `drill_log.md` is required.

The drill is also re-run, out of band, whenever any of the following
change:

- The thresholds, `for:` windows, or labels in
  `prometheus/audit_alerts.yml`.
- The metric labels emitted by `audit_record_failures_total` (see
  `apps/common/AUDIT_METRICS.md`).
- The on-call routing — new pager target, new drill channel, new
  severity → receiver mapping in Alertmanager.

## Drill log

Drill results are appended to
[`jump/backend/ops/drill_log.md`](./drill_log.md), newest entry on top.
That file is the single source of truth for "when did we last prove
the alert chain works." It is read by:

- The incoming on-call primary, during handover (above).
- Anyone changing the alert thresholds or routing, to decide whether
  the change needs an out-of-band drill before merging.

Each entry must include: date, who ran it, environment, which alerts
fired, time from first failure to alert (warning and page
separately), and anything that surprised you. Use the template at
the top of `drill_log.md` — do not invent your own format, the
incoming primary needs to be able to scan the log quickly.

If the drill **fails** (alert did not fire, fired late, fired in the
wrong channel, resolved silently, labels wrong, dashboard panel did
not break down by label) the log entry is still written, and a
follow-up issue is opened **before** the handover ends. A failed
drill that is not written down is indistinguishable from a drill
that was never run.

## Between drills: staging canary

The quarterly cadence is the floor, not the ceiling. Threshold drift
between drills is caught by a nightly Celery Beat job in **staging
only** that runs the warning-threshold variant of
`force_audit_failure` and asserts the `AuditRecordFailuresWarning`
alert fires within the documented window. See
[`README.md`](./README.md) under **Staging canary** for the schedule
entry and the assertion script. The canary catches "someone bumped
the threshold and nobody noticed"; the quarterly drill catches
everything else (routing, dashboard, resolve notifications, human
muscle memory).

The canary runs in staging, never in prod — `force_audit_failure`
drops audit rows by design.

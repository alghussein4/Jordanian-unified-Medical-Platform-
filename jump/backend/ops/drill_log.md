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

## Entries

_No drills recorded yet. First drill is due before the next on-call
handover — see `ONCALL_HANDOVER.md`._

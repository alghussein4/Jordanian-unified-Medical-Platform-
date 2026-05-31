#!/usr/bin/env python3
"""Validate the (alertname -> required-label-set) contract the staging
audit canary depends on, plus the on-call annotation contract.

``promtool check rules`` validates that ``audit_alerts.yml`` parses,
but it does not enforce that each rule still carries the labels the
canary's Alertmanager matcher relies on. If someone renames or drops
``severity``, ``service`` or ``component`` on either audited rule, the
file still lints clean but the canary silently stops matching.

It also does not enforce the annotation contract the on-call runbook
relies on. Every audited rule must carry non-empty ``summary``,
``description`` and ``runbook`` annotations — if the ``runbook`` URL
is deleted or blanked, on-call pages still fire but without a link to
remediation.

This script is a lightweight CI gate (PyYAML-only, no Django, no app
imports) so it can run in the same job as ``promtool check rules``
without dragging the full backend test environment in. The Django test
``apps.common.tests.test_audit_alert_rule_labels`` provides the
stronger version of the same check, sourcing the expected severity
from the canary spec itself.

Exit code: 0 on success, 1 on contract violation.
"""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import urlsplit

import yaml


RULE_DIR = Path(__file__).resolve().parent
RULE_FILE = RULE_DIR / "audit_alerts.yml"

EXPECTED_RULE_LABELS: dict[str, dict[str, str]] = {
    "AuditRecordFailuresWarning": {
        "severity": "warning",
        "service": "jump-backend",
        "component": "audit-trail",
    },
    "AuditRecordFailuresPage": {
        "severity": "page",
        "service": "jump-backend",
        "component": "audit-trail",
    },
    # Deadman signals for the /api/v1/metrics scraper (added in the
    # scraper-down work). These have no backing canary spec, so the
    # severity is pinned literally here: a rename/drop of
    # severity/service/component would re-route or drop the alert in
    # Alertmanager, so the contract must catch it at PR time.
    "MetricsScrapeAbsent": {
        "severity": "warning",
        "service": "jump-backend",
        "component": "audit-trail",
    },
    "MetricsScrapeFailing": {
        "severity": "warning",
        "service": "jump-backend",
        "component": "audit-trail",
    },
}

# Annotations the on-call runbook relies on. ``summary`` and
# ``description`` are what shows up in the page/Slack notification;
# ``runbook`` is the link to the remediation doc. If any of these are
# deleted or blanked, the page still fires but on-call is left without
# context or a link — catch it at PR time instead.
REQUIRED_ANNOTATIONS: tuple[str, ...] = ("summary", "description", "runbook")

# Substrings that mark a ``runbook`` annotation as an unfilled
# placeholder. The annotation-presence check only catches a missing or
# blank value, so a literal ``REPLACE_ME`` / ``TODO`` URL still passes
# it — but on-call would be paged with a dead link. Matched
# case-insensitively against the trimmed URL.
RUNBOOK_PLACEHOLDER_MARKERS: tuple[str, ...] = (
    "REPLACE_ME",
    "TODO",
    "FIXME",
    "example.com",
)

# Allow-list of approved runbook hosts. Every ``runbook`` annotation
# URL must live on one of these hosts. The audited runbooks live in
# this repo on GitHub, so ``github.com`` is the canonical host; a
# typo'd or stale host (``githhub.com``, an old fork, a personal
# gist host) would otherwise pass the placeholder/https checks and
# silently page on-call to a dead link. Matched case-insensitively
# against the URL's host component (port stripped).
APPROVED_RUNBOOK_HOSTS: frozenset[str] = frozenset({
    "github.com",
})


def _load_rules_by_alertname(path: Path) -> dict[str, dict]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rules: dict[str, dict] = {}
    for group in doc.get("groups") or []:
        for rule in group.get("rules") or []:
            name = rule.get("alert")
            if name:
                rules[name] = rule
    return rules


def discover_rule_files(directory: Path = RULE_DIR) -> list[Path]:
    """Return every Prometheus *alert rule* file under ``directory``.

    A file qualifies if it parses as YAML with a top-level ``groups``
    list containing at least one ``rules`` entry with an ``alert`` key.
    Sibling configs like ``scrape.yml`` / ``remote_write.yml`` use
    different top-level keys and are skipped, so this picks up any
    new rule file dropped into the directory without an explicit
    allow-list to maintain.
    """
    found: list[Path] = []
    for path in sorted(directory.glob("*.yml")):
        try:
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            continue
        if not isinstance(doc, dict):
            continue
        groups = doc.get("groups")
        if not isinstance(groups, list):
            continue
        for group in groups:
            if not isinstance(group, dict):
                continue
            for rule in group.get("rules") or []:
                if isinstance(rule, dict) and rule.get("alert"):
                    found.append(path)
                    break
            else:
                continue
            break
    return found


def check_runbook_hosts(path: Path) -> list[str]:
    """Apply the runbook-URL shape check to every alert in ``path``.

    The audit-specific label/annotation contract in :func:`check` only
    runs on ``audit_alerts.yml``; this check is the cross-file gate
    so any rule file the team owns also fails the lint when its
    ``runbook`` annotation points off the approved-host allow-list
    (or is otherwise malformed). Rules without a ``runbook`` are
    skipped here — presence is enforced for audit rules by
    :func:`check`, and non-audit files can grow their own presence
    contract separately.
    """
    errors: list[str] = []
    for alertname, rule in _load_rules_by_alertname(path).items():
        annotations = rule.get("annotations") or {}
        if not isinstance(annotations, dict):
            continue
        if "runbook" not in annotations:
            continue
        value = annotations["runbook"]
        if isinstance(value, str) and value.strip() == "":
            continue
        errors.extend(_check_runbook_url(path, alertname, value))
    return errors


def check(path: Path = RULE_FILE) -> list[str]:
    rules = _load_rules_by_alertname(path)
    errors: list[str] = []
    for alertname, expected in EXPECTED_RULE_LABELS.items():
        rule = rules.get(alertname)
        if rule is None:
            errors.append(
                f"{path.name}: alert rule {alertname!r} is missing — the "
                f"staging canary asserts on it. If renamed, update "
                f"apps/common/tasks.py to mirror the new name."
            )
            continue
        actual = dict(rule.get("labels") or {})
        for key, want in expected.items():
            if key not in actual:
                errors.append(
                    f"{path.name}: rule {alertname!r} is missing required "
                    f"label {key!r} (expected {key}={want!r}). The canary's "
                    f"Alertmanager matcher relies on it."
                )
            elif actual[key] != want:
                errors.append(
                    f"{path.name}: rule {alertname!r} has label "
                    f"{key}={actual[key]!r}, but the canary asserts "
                    f"{key}={want!r}. Update the rule or the canary so "
                    f"they agree."
                )
        annotations = dict(rule.get("annotations") or {})
        for key in REQUIRED_ANNOTATIONS:
            if key not in annotations:
                errors.append(
                    f"{path.name}: rule {alertname!r} is missing required "
                    f"annotation {key!r}. The on-call runbook relies on "
                    f"it — without it the page fires with no context or "
                    f"remediation link."
                )
                continue
            value = annotations[key]
            if value is None or (
                isinstance(value, str) and value.strip() == ""
            ):
                errors.append(
                    f"{path.name}: rule {alertname!r} has an empty "
                    f"annotation {key!r}. The on-call runbook relies on "
                    f"it — restore a non-empty value (for {key!r}, the "
                    f"runbook URL / summary / description on-call reads "
                    f"when paged)."
                )
                continue
            if key == "runbook":
                errors.extend(_check_runbook_url(path, alertname, value))
    return errors


def _check_runbook_url(path: Path, alertname: str, value: object) -> list[str]:
    """Validate the shape of a ``runbook`` annotation URL.

    The annotation-presence check already covers missing/blank values;
    this catches the next failure mode: a URL that is present but
    points nowhere on-call can actually reach (placeholder host left
    in from a template, an http:// link, or a non-URL string).
    """
    errors: list[str] = []
    if not isinstance(value, str):
        errors.append(
            f"{path.name}: rule {alertname!r} has a non-string "
            f"'runbook' annotation ({value!r}). Set it to an https:// "
            f"URL pointing at the remediation doc."
        )
        return errors
    url = value.strip()
    if not url.lower().startswith("https://"):
        errors.append(
            f"{path.name}: rule {alertname!r} has 'runbook' URL "
            f"{url!r}, which is not an https:// URL. On-call follows "
            f"this link from a page; require https so the link "
            f"resolves outside the office network."
        )
        return errors
    lowered = url.lower()
    for marker in RUNBOOK_PLACEHOLDER_MARKERS:
        if marker.lower() in lowered:
            errors.append(
                f"{path.name}: rule {alertname!r} has placeholder "
                f"'runbook' URL {url!r} (contains {marker!r}). "
                f"Replace it with the real remediation URL before "
                f"the rule ships — on-call would otherwise be paged "
                f"with a dead link."
            )
            return errors
    host = (urlsplit(url).hostname or "").lower()
    if host not in APPROVED_RUNBOOK_HOSTS:
        approved = ", ".join(sorted(APPROVED_RUNBOOK_HOSTS))
        errors.append(
            f"{path.name}: rule {alertname!r} has 'runbook' URL "
            f"{url!r} on host {host!r}, which is not on the approved "
            f"runbook-host allow-list ({approved}). A typo'd or stale "
            f"host would page on-call to a dead link — point this at "
            f"an approved host, or extend APPROVED_RUNBOOK_HOSTS in "
            f"check_alert_rule_labels.py if a new canonical host has "
            f"been agreed on."
        )
    return errors


def main() -> int:
    errors = check()
    rule_files = discover_rule_files()
    for path in rule_files:
        if path == RULE_FILE:
            # check() already runs the full audit-rule contract,
            # including runbook-host, on this file.
            continue
        errors.extend(check_runbook_hosts(path))
    if errors:
        sys.stderr.write(
            "Alert-rule contract violated:\n"
            + "".join(f"  - {e}\n" for e in errors)
        )
        return 1
    print(
        f"OK: {len(EXPECTED_RULE_LABELS)} audit alert rule(s) carry the "
        f"label set the staging canary asserts on, and non-empty "
        f"{', '.join(REQUIRED_ANNOTATIONS)} annotations for on-call. "
        f"Runbook hosts on the approved allow-list across "
        f"{len(rule_files)} rule file(s): "
        f"{', '.join(p.name for p in rule_files)}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

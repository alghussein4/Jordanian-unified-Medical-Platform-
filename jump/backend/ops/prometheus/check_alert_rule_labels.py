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


RULE_FILE = Path(__file__).resolve().parent / "audit_alerts.yml"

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
    if errors:
        sys.stderr.write(
            "Audit-alert label contract violated:\n"
            + "".join(f"  - {e}\n" for e in errors)
        )
        return 1
    print(
        f"OK: {len(EXPECTED_RULE_LABELS)} audit alert rule(s) carry the "
        f"label set the staging canary asserts on, and non-empty "
        f"{', '.join(REQUIRED_ANNOTATIONS)} annotations for on-call."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

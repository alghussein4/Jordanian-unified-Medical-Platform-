"""Label-contract test for ``ops/prometheus/audit_alerts.yml``.

``promtool check rules`` validates that the rule file parses, but it
does not enforce the *semantic* contract the staging canary depends on:
each audited alert rule must emit a specific ``(severity, service,
component)`` label set so the canary's Alertmanager matchers actually
match. If someone renames or drops one of those labels in
``audit_alerts.yml`` the rule file still lints clean, but the canary
silently stops matching (false failure — or, with a loose matcher,
false pass).

This test loads the YAML directly and asserts the contract per alert,
naming the offending label in the failure message so the PR author sees
the drift before staging does.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from django.test import SimpleTestCase

from apps.common import tasks


RULE_FILE = (
    Path(tasks.__file__).resolve().parents[2]
    / "ops" / "prometheus" / "audit_alerts.yml"
)

# The (severity, service, component) tuple each rule must carry. The
# severity is sourced from the canary spec the rule backs, so a rename
# on either side surfaces here rather than at 04:17 UTC in staging.
EXPECTED_RULE_LABELS: dict[str, dict[str, str]] = {
    tasks._WARNING_CANARY.alert_name: {
        "severity": tasks._WARNING_CANARY.severity,
        "service": "jump-backend",
        "component": "audit-trail",
    },
    tasks._PAGE_CANARY.alert_name: {
        "severity": tasks._PAGE_CANARY.severity,
        "service": "jump-backend",
        "component": "audit-trail",
    },
}


def _load_rules_by_alertname() -> dict[str, dict]:
    doc = yaml.safe_load(RULE_FILE.read_text(encoding="utf-8")) or {}
    rules: dict[str, dict] = {}
    for group in doc.get("groups") or []:
        for rule in group.get("rules") or []:
            name = rule.get("alert")
            if name:
                rules[name] = rule
    return rules


class AuditAlertRuleLabelContractTests(SimpleTestCase):
    def setUp(self) -> None:
        self.rules = _load_rules_by_alertname()

    def test_every_canary_covered_rule_is_present(self):
        missing = sorted(set(EXPECTED_RULE_LABELS) - set(self.rules))
        self.assertFalse(
            missing,
            msg=(
                f"audit_alerts.yml is missing alert rule(s) the canary "
                f"asserts on: {missing}. If a rule was renamed, update "
                f"apps.common.tasks to mirror the new name."
            ),
        )

    def test_each_rule_emits_the_label_set_the_canary_asserts(self):
        for alertname, expected in EXPECTED_RULE_LABELS.items():
            with self.subTest(alert=alertname):
                rule = self.rules.get(alertname)
                self.assertIsNotNone(
                    rule,
                    msg=(
                        f"Rule {alertname!r} not found in "
                        f"{RULE_FILE} (covered by separate presence test)."
                    ),
                )
                actual = dict(rule.get("labels") or {})
                for key, want in expected.items():
                    self.assertIn(
                        key,
                        actual,
                        msg=(
                            f"Rule {alertname!r} in {RULE_FILE.name} is "
                            f"missing required label {key!r}. The staging "
                            f"canary's Alertmanager matcher relies on "
                            f"this label — without it the canary will "
                            f"silently stop matching."
                        ),
                    )
                    self.assertEqual(
                        actual[key],
                        want,
                        msg=(
                            f"Rule {alertname!r} in {RULE_FILE.name} has "
                            f"label {key}={actual[key]!r}, but the canary "
                            f"asserts {key}={want!r}. Update the rule or "
                            f"the canary so they agree."
                        ),
                    )

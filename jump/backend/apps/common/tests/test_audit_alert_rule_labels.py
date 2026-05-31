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

import importlib.util
import tempfile
import textwrap
from pathlib import Path

import yaml
from django.test import SimpleTestCase

from apps.common import tasks


def _load_check_module():
    """Import the CI lint script as a module without adding ops/ to sys.path."""
    script_path = (
        Path(tasks.__file__).resolve().parents[2]
        / "ops" / "prometheus" / "check_alert_rule_labels.py"
    )
    spec = importlib.util.spec_from_file_location(
        "ops_check_alert_rule_labels", script_path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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
    # Deadman signals for the /api/v1/metrics scraper. Unlike the
    # audit rules above, these are not backed by a canary spec, so the
    # severity is pinned literally: a rename/drop of these labels would
    # silently re-route or drop the alert in Alertmanager.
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


class RunbookUrlShapeCheckTests(SimpleTestCase):
    """Unit tests for the CI lint that gates runbook URL shape.

    The annotation-presence check covers missing/blank runbook URLs.
    These tests pin down the additional shape contract: the URL must
    be https and must not be a placeholder (REPLACE_ME / TODO /
    example.com), so on-call is never paged with a dead link.
    """

    def setUp(self) -> None:
        self.module = _load_check_module()

    def _run(self, runbook_value):
        return self.module._check_runbook_url(
            Path("audit_alerts.yml"), "TestAlert", runbook_value
        )

    def test_https_url_with_real_host_passes(self):
        self.assertEqual(
            self._run("https://github.com/org/repo/blob/main/runbooks/audit.md"),
            [],
        )

    def test_http_url_is_rejected(self):
        errors = self._run("http://docs.internal/runbooks/audit.md")
        self.assertEqual(len(errors), 1)
        self.assertIn("'TestAlert'", errors[0])
        self.assertIn("not an https://", errors[0])
        self.assertIn("http://docs.internal/runbooks/audit.md", errors[0])

    def test_replace_me_placeholder_is_rejected(self):
        url = "https://github.com/REPLACE_ME/runbooks/audit-trail-failures.md"
        errors = self._run(url)
        self.assertEqual(len(errors), 1)
        self.assertIn("'TestAlert'", errors[0])
        self.assertIn(url, errors[0])
        self.assertIn("REPLACE_ME", errors[0])

    def test_todo_placeholder_is_rejected(self):
        errors = self._run("https://runbooks.internal/TODO-audit.md")
        self.assertEqual(len(errors), 1)
        self.assertIn("TODO", errors[0])

    def test_example_com_placeholder_is_rejected(self):
        errors = self._run("https://example.com/runbooks/audit.md")
        self.assertEqual(len(errors), 1)
        self.assertIn("example.com", errors[0])

    def test_non_string_value_is_rejected(self):
        errors = self._run(42)
        self.assertEqual(len(errors), 1)
        self.assertIn("non-string", errors[0])

    def test_url_on_approved_host_passes(self):
        approved = sorted(self.module.APPROVED_RUNBOOK_HOSTS)[0]
        self.assertEqual(
            self._run(f"https://{approved}/org/repo/blob/main/runbooks/x.md"),
            [],
        )

    def test_url_on_unapproved_host_is_rejected(self):
        errors = self._run("https://runbooks.notourdomain.io/audit.md")
        self.assertEqual(len(errors), 1)
        self.assertIn("'TestAlert'", errors[0])
        self.assertIn("runbooks.notourdomain.io", errors[0])
        self.assertIn("allow-list", errors[0])

    def test_typo_of_approved_host_is_rejected(self):
        errors = self._run("https://githhub.com/org/repo/runbooks/audit.md")
        self.assertEqual(len(errors), 1)
        self.assertIn("githhub.com", errors[0])
        self.assertIn("allow-list", errors[0])

    def test_discover_rule_files_picks_up_audit_alerts_and_skips_configs(self):
        """The discovery helper finds rule files by structure, not name.

        ``audit_alerts.yml`` is a rule file (``groups`` → ``rules`` →
        ``alert``) and must be picked up; sibling configs like
        ``scrape.yml`` / ``remote_write.yml`` use different top-level
        keys and must be skipped so the cross-file lint doesn't try to
        read alert annotations out of a scrape config.
        """
        found = self.module.discover_rule_files()
        names = {p.name for p in found}
        self.assertIn("audit_alerts.yml", names)
        self.assertNotIn("scrape.yml", names)
        self.assertNotIn("remote_write.yml", names)

    def test_runbook_host_check_runs_on_a_non_audit_rule_file(self):
        """A non-audit rule file with an off-allow-list runbook host fails.

        This is the cross-file gate the task adds: even though the
        audit-specific label contract only applies to
        ``audit_alerts.yml``, every rule file the team owns must have
        its ``runbook`` annotation point at an approved host. The
        failure message must name the file, the rule, and the
        offending host so on-call can find it from the lint output.
        """
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            bad_file = tmp_dir / "scrape_alerts.yml"
            bad_file.write_text(
                textwrap.dedent(
                    """
                    groups:
                      - name: jump-scrape
                        rules:
                          - alert: ScrapeTargetDown
                            expr: up == 0
                            for: 5m
                            labels:
                              severity: warning
                            annotations:
                              summary: "Scrape target down"
                              description: "A scrape target stopped responding."
                              runbook: https://githhub.com/org/repo/runbooks/scrape.md
                    """
                ).strip()
                + "\n",
                encoding="utf-8",
            )
            errors = self.module.check_runbook_hosts(bad_file)
        self.assertEqual(len(errors), 1, msg=errors)
        msg = errors[0]
        self.assertIn("scrape_alerts.yml", msg)
        self.assertIn("ScrapeTargetDown", msg)
        self.assertIn("githhub.com", msg)
        self.assertIn("allow-list", msg)

    def test_runbook_host_check_passes_on_a_non_audit_rule_file(self):
        """A non-audit rule file with an approved host produces no errors."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            good_file = tmp_dir / "scrape_alerts.yml"
            good_file.write_text(
                textwrap.dedent(
                    """
                    groups:
                      - name: jump-scrape
                        rules:
                          - alert: ScrapeTargetDown
                            expr: up == 0
                            for: 5m
                            labels:
                              severity: warning
                            annotations:
                              summary: "Scrape target down"
                              description: "A scrape target stopped responding."
                              runbook: https://github.com/org/repo/runbooks/scrape.md
                    """
                ).strip()
                + "\n",
                encoding="utf-8",
            )
            errors = self.module.check_runbook_hosts(good_file)
        self.assertEqual(errors, [])

    def test_full_check_accepts_current_runbook_urls(self):
        """The committed ``audit_alerts.yml`` runbook URLs satisfy the lint.

        Every ``runbook`` annotation in the file must be https, must
        not contain a placeholder marker, and must live on an
        approved runbook host. If a future edit drops one of those,
        this end-to-end check fails alongside the targeted unit tests.
        """
        errors = self.module.check(RULE_FILE)
        runbook_errors = [e for e in errors if "runbook" in e.lower()]
        self.assertEqual(
            runbook_errors,
            [],
            msg=(
                f"Expected no runbook-URL errors from current "
                f"audit_alerts.yml, got: {runbook_errors}"
            ),
        )

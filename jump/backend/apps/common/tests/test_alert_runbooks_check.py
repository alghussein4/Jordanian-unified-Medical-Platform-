"""Unit tests for ``ops/prometheus/check_alert_runbooks.py``.

The audit-only label-contract lint enforces the runbook URL shape on
the two audited rules in ``audit_alerts.yml``. This sibling lint
extends the same contract across every rule file under
``jump/backend/ops/prometheus/`` so that a new alert rule (in any
file or group) cannot ship with a non-https or placeholder runbook
URL — the same dead-link-on-page risk that motivated the original
check.

These tests pin down the cross-file behaviour: the script walks every
rule file, applies the shape contract per rule, and names the file,
the rule, and the offending URL in the failure message.
"""

from __future__ import annotations

import importlib.util
import textwrap
from pathlib import Path

from django.test import SimpleTestCase

from apps.common import tasks


def _load_check_module():
    script_path = (
        Path(tasks.__file__).resolve().parents[2]
        / "ops" / "prometheus" / "check_alert_runbooks.py"
    )
    spec = importlib.util.spec_from_file_location(
        "ops_check_alert_runbooks", script_path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_rule_file(directory: Path, name: str, runbook: str | None,
                     alertname: str = "SomeAlert") -> Path:
    if runbook is None:
        ann_block = '          summary: "x"\n'
    else:
        ann_block = (
            '          summary: "x"\n'
            f'          runbook: {runbook}\n'
        )
    body = textwrap.dedent(
        f"""\
        groups:
          - name: g
            rules:
              - alert: {alertname}
                expr: vector(1)
                for: 1m
                labels:
                  severity: warning
                annotations:
        """
    ) + ann_block
    path = directory / name
    path.write_text(body, encoding="utf-8")
    return path


class AlertRunbooksCheckTests(SimpleTestCase):
    def setUp(self) -> None:
        self.module = _load_check_module()

    def test_walks_every_rule_file_in_directory(self):
        # Two separate rule files, each with a placeholder URL. The
        # check must surface a violation per file, not stop at the
        # first one.
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            _write_rule_file(
                d, "a_alerts.yml",
                "https://example.com/REPLACE_ME/a.md",
                alertname="AlertA",
            )
            _write_rule_file(
                d, "b_alerts.yml",
                "https://example.com/REPLACE_ME/b.md",
                alertname="AlertB",
            )
            errors = self.module.check(d)
            joined = "\n".join(errors)
            self.assertIn("a_alerts.yml", joined)
            self.assertIn("b_alerts.yml", joined)
            self.assertIn("AlertA", joined)
            self.assertIn("AlertB", joined)

    def test_http_url_is_rejected_and_names_file_rule_and_url(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            _write_rule_file(
                d, "x_alerts.yml",
                "http://docs.internal/runbooks/x.md",
                alertname="AlertX",
            )
            errors = [
                e for e in self.module.check(d)
                if "AlertX" in e
            ]
            self.assertEqual(len(errors), 1, errors)
            self.assertIn("x_alerts.yml", errors[0])
            self.assertIn("AlertX", errors[0])
            self.assertIn("http://docs.internal/runbooks/x.md", errors[0])
            self.assertIn("not an https://", errors[0])

    def test_https_url_with_no_placeholder_passes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            _write_rule_file(
                d, "ok_alerts.yml",
                "https://docs.internal.example.org/runbooks/ok.md",
                alertname="AlertOK",
            )
            errors = self.module.check(d)
            self.assertEqual(errors, [], errors)

    def test_skips_non_rule_yaml_fragments(self):
        # A scrape_configs / remote_write fragment has no top-level
        # ``groups:`` key and must not be treated as a rule file. If
        # it were, the check would emit a misleading parse error or
        # iterate zero rules but otherwise succeed; either way it
        # should not crash and a valid sibling rule file must still
        # be checked.
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "scrape.yml").write_text(
                "scrape_configs:\n  - job_name: x\n", encoding="utf-8",
            )
            _write_rule_file(
                d, "rules.yml",
                "http://x/runbooks/y.md",
                alertname="AlertY",
            )
            errors = self.module.check(d)
            self.assertTrue(
                any("AlertY" in e for e in errors),
                msg=f"Expected sibling rule file to still be checked: {errors}",
            )
            self.assertFalse(
                any("scrape.yml" in e for e in errors),
                msg=f"Scrape-config fragment should be skipped: {errors}",
            )

    def test_repo_audit_alerts_pass_the_check(self):
        # The real ``jump/backend/ops/prometheus/`` directory must pass
        # the check — if a rule slipped in with a non-https or
        # placeholder runbook URL, this test fails loudly with the
        # file/rule/URL named.
        errors = self.module.check()
        self.assertEqual(errors, [], "\n".join(errors))

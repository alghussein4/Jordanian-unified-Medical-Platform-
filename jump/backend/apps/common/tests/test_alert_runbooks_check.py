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

    def _repo_root(self) -> Path:
        # .../jump/backend/ops/prometheus/check_alert_runbooks.py -> repo root.
        return Path(self.module.__file__).resolve().parents[4]

    def _blob_url(self, path: str) -> str:
        return (
            "https://github.com/Org/repo/blob/main/" + path
        )

    def test_in_repo_runbook_with_missing_file_is_flagged(self):
        # A GitHub blob URL pointing at an in-repo runbook path that does
        # not exist on disk must be flagged — the link would 404
        # mid-incident.
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            missing = (
                "jump/backend/ops/runbooks/this-file-does-not-exist.md"
            )
            _write_rule_file(
                d, "missing_alerts.yml",
                self._blob_url(missing),
                alertname="AlertMissingFile",
            )
            errors = [
                e for e in self.module.check(d) if "AlertMissingFile" in e
            ]
            self.assertEqual(len(errors), 1, errors)
            self.assertIn("does not exist on disk", errors[0])
            self.assertIn(missing, errors[0])

    def test_in_repo_runbook_with_existing_file_no_anchor_passes(self):
        # A blob URL pointing at a real committed runbook (no anchor)
        # passes.
        real = "jump/backend/ops/runbooks/audit-trail-failures.md"
        self.assertTrue(
            (self._repo_root() / real).is_file(),
            "fixture assumes the real runbook is committed",
        )
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            _write_rule_file(
                d, "ok_alerts.yml",
                self._blob_url(real),
                alertname="AlertRealFile",
            )
            errors = [
                e for e in self.module.check(d) if "AlertRealFile" in e
            ]
            self.assertEqual(errors, [], errors)

    def test_in_repo_runbook_with_missing_anchor_is_flagged(self):
        # The file exists but the ``#anchor`` does not match any heading
        # in it — on-call lands on the runbook but misses the section.
        real = "jump/backend/ops/runbooks/audit-trail-failures.md"
        anchor = "no-such-heading-anywhere"
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            _write_rule_file(
                d, "anchor_alerts.yml",
                self._blob_url(real) + "#" + anchor,
                alertname="AlertBadAnchor",
            )
            errors = [
                e for e in self.module.check(d) if "AlertBadAnchor" in e
            ]
            self.assertEqual(len(errors), 1, errors)
            self.assertIn("no heading matching", errors[0])
            self.assertIn(anchor, errors[0])
            # A missing anchor is reported as an anchor problem, not a
            # missing-file problem.
            self.assertNotIn("does not exist on disk", errors[0])

    def test_in_repo_runbook_with_matching_anchor_passes(self):
        # The file exists and the ``#anchor`` resolves to a real heading
        # ("## Routing-check heartbeat watchdog absent").
        real = "jump/backend/ops/runbooks/audit-trail-failures.md"
        anchor = "routing-check-heartbeat-watchdog-absent"
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            _write_rule_file(
                d, "good_anchor_alerts.yml",
                self._blob_url(real) + "#" + anchor,
                alertname="AlertGoodAnchor",
            )
            errors = [
                e for e in self.module.check(d) if "AlertGoodAnchor" in e
            ]
            self.assertEqual(errors, [], errors)

    def test_heading_slugs_match_github_conventions(self):
        # The slugifier mirrors GitHub: lower-case, punctuation dropped,
        # spaces -> hyphens, backticks stripped, and duplicate headings
        # get ``-1`` / ``-2`` suffixes. Headings inside fenced code
        # blocks are ignored.
        md = textwrap.dedent(
            """\
            # Top Heading!
            ## A `code` section, with punctuation
            ## A `code` section, with punctuation

            ```
            # not a heading (inside a fence)
            ```

            ### Routing-check heartbeat watchdog absent
            """
        )
        slugs = self.module._heading_slugs(md)
        self.assertIn("top-heading", slugs)
        self.assertIn("a-code-section-with-punctuation", slugs)
        self.assertIn("a-code-section-with-punctuation-1", slugs)
        self.assertIn("routing-check-heartbeat-watchdog-absent", slugs)
        self.assertNotIn("not-a-heading-inside-a-fence", slugs)

    def _write_runbook_and_alert(self, directory: Path, anchor: str,
                                 headings: str) -> None:
        """Write a runbook markdown file under the in-repo runbooks
        path and an alert rule whose runbook URL targets that file with
        ``anchor``. The directory is laid out so the check resolves the
        in-repo relative path correctly.
        """
        runbooks_dir = directory / "jump" / "backend" / "ops" / "runbooks"
        runbooks_dir.mkdir(parents=True, exist_ok=True)
        (runbooks_dir / "rb.md").write_text(headings, encoding="utf-8")
        prom_dir = directory / "jump" / "backend" / "ops" / "prometheus"
        prom_dir.mkdir(parents=True, exist_ok=True)
        url = (
            "https://github.com/acme/jump/blob/main/"
            "jump/backend/ops/runbooks/rb.md" + anchor
        )
        _write_rule_file(prom_dir, "a_alerts.yml", url, alertname="AlertA")
        # Point the module's REPO_ROOT at our temp tree so the bare
        # in-repo path resolves to the file we just wrote.
        self.module.REPO_ROOT = directory

    def test_valid_anchor_passes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            self._write_runbook_and_alert(
                d,
                anchor="#how-to-confirm-its-real",
                headings=(
                    "# Runbook\n\n"
                    "## How to confirm it's real\n\nbody\n"
                ),
            )
            prom_dir = d / "jump" / "backend" / "ops" / "prometheus"
            errors = self.module.check(prom_dir)
            self.assertEqual(errors, [], "\n".join(errors))

    def test_missing_anchor_is_flagged(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            self._write_runbook_and_alert(
                d,
                anchor="#no-such-section",
                headings=(
                    "# Runbook\n\n"
                    "## How to confirm it's real\n\nbody\n"
                ),
            )
            prom_dir = d / "jump" / "backend" / "ops" / "prometheus"
            errors = [e for e in self.module.check(prom_dir)
                      if "AlertA" in e]
            self.assertEqual(len(errors), 1, errors)
            self.assertIn("a_alerts.yml", errors[0])
            self.assertIn("AlertA", errors[0])
            self.assertIn("no-such-section", errors[0])
            self.assertIn("rb.md", errors[0])

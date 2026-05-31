#!/usr/bin/env python3
"""Self-guard tests for ``ops/check_dashboard_layout.py``.

That module holds two cross-panel structural lints — uid/title import-slot
uniqueness and panel gridPos no-overlap — that ``promtool`` and the Grafana
panel-PromQL lint never exercise. They used to live as untested heredoc
strings inside ``.github/workflows/grafana-dashboard-lint.yml``, where a
refactor that inverted the overlap comparison or stopped walking row
children would pass CI on the current clean dashboard and silently stop
catching the very bugs the jobs exist to prevent.

These tests pin the extracted logic so such a regression fails the PR. They
deliberately use only the standard library (no Django, no third-party
packages) so the CI job can run them with a bare ``python`` — the same way
the sibling ``check_*`` scripts run — without a Django bootstrap. Run
standalone:

    python jump/backend/apps/common/tests/test_dashboard_layout_check.py
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path


def _load_check_module():
    """Import ``ops/check_dashboard_layout.py`` by path (no sys.path edits)."""
    # This file lives at jump/backend/apps/common/tests/<this>.py, so the ops
    # script is four parents up, under ops/.
    script_path = (
        Path(__file__).resolve().parents[3]
        / "ops" / "check_dashboard_layout.py"
    )
    spec = importlib.util.spec_from_file_location(
        "ops_check_dashboard_layout", script_path
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CHECK = _load_check_module()


def _panel(pid, x, y, w, h, **extra):
    panel = {"id": pid, "title": f"panel {pid}", "gridPos": {"x": x, "y": y, "w": w, "h": h}}
    panel.update(extra)
    return panel


class GridPosOverlapTests(unittest.TestCase):
    """Pin ``panel_overlaps`` against the layout shapes that matter."""

    def test_identical_gridpos_is_caught(self):
        dashboard = {
            "panels": [_panel(1, 0, 0, 12, 8), _panel(2, 0, 0, 12, 8)],
        }
        self.assertEqual(len(CHECK.panel_overlaps(dashboard)), 1)

    def test_partial_overlap_is_caught(self):
        # B starts inside A on both axes — interiors intersect.
        dashboard = {
            "panels": [_panel(1, 0, 0, 12, 8), _panel(2, 6, 4, 12, 8)],
        }
        self.assertEqual(len(CHECK.panel_overlaps(dashboard)), 1)

    def test_edge_touching_horizontally_is_not_flagged(self):
        # A occupies x[0,8), B starts exactly at x=8 — adjacent, not over.
        dashboard = {
            "panels": [_panel(1, 0, 0, 8, 8), _panel(2, 8, 0, 8, 8)],
        }
        self.assertEqual(CHECK.panel_overlaps(dashboard), [])

    def test_edge_touching_vertically_is_not_flagged(self):
        # A occupies y[0,8), B starts exactly at y=8 — stacked, not over.
        dashboard = {
            "panels": [_panel(1, 0, 0, 24, 8), _panel(2, 0, 8, 24, 8)],
        }
        self.assertEqual(CHECK.panel_overlaps(dashboard), [])

    def test_row_nested_panels_compared_only_within_container(self):
        # The row marker sits at top-level y=0..1 and its child panel also
        # uses y=0 (child coords are relative to the row's own space). A naive
        # check that compared the row marker against its children — or flattened
        # everything into one coordinate space — would invent an overlap here.
        dashboard = {
            "panels": [
                {
                    "id": 10,
                    "type": "row",
                    "title": "Section",
                    "gridPos": {"x": 0, "y": 0, "w": 24, "h": 1},
                    "panels": [
                        _panel(11, 0, 0, 12, 8),
                        _panel(12, 12, 0, 12, 8),
                    ],
                },
            ],
        }
        self.assertEqual(CHECK.panel_overlaps(dashboard), [])

    def test_overlap_inside_a_row_is_still_caught(self):
        dashboard = {
            "panels": [
                {
                    "id": 10,
                    "type": "row",
                    "title": "Section",
                    "gridPos": {"x": 0, "y": 0, "w": 24, "h": 1},
                    "panels": [
                        _panel(11, 0, 0, 12, 8),
                        _panel(12, 6, 0, 12, 8),
                    ],
                },
            ],
        }
        records = CHECK.panel_overlaps(dashboard)
        self.assertEqual(len(records), 1)
        self.assertIn("row #10", records[0]["where"])

    def test_panel_without_gridpos_is_skipped(self):
        dashboard = {
            "panels": [
                {"id": 1, "title": "no grid"},
                _panel(2, 0, 0, 12, 8),
            ],
        }
        self.assertEqual(CHECK.panel_overlaps(dashboard), [])

    def test_committed_dashboard_layout_is_clean(self):
        # Regression anchor: the real dashboard must keep passing.
        path = (
            Path(CHECK.__file__).resolve().parent
            / "grafana" / "audit_trail_dashboard.json"
        )
        dashboard = json.loads(path.read_text())
        self.assertEqual(CHECK.panel_overlaps(dashboard), [])


class OverlapPredicateTests(unittest.TestCase):
    """Directly pin the half-open intersection test."""

    def test_overlapping_interiors(self):
        self.assertTrue(CHECK.overlaps((0, 0, 10, 10), (5, 5, 10, 10)))

    def test_shared_edge_is_not_overlap(self):
        self.assertFalse(CHECK.overlaps((0, 0, 8, 8), (8, 0, 8, 8)))

    def test_disjoint_is_not_overlap(self):
        self.assertFalse(CHECK.overlaps((0, 0, 4, 4), (10, 10, 4, 4)))


class UidTitleUniquenessTests(unittest.TestCase):
    """Pin ``uid_title_issues`` against the import-slot failure modes."""

    def test_unique_uid_and_title_pass(self):
        dashboards = [
            ("a.json", {"uid": "a", "title": "Alpha"}),
            ("b.json", {"uid": "b", "title": "Beta"}),
        ]
        collisions, missing = CHECK.uid_title_issues(dashboards)
        self.assertEqual(collisions, [])
        self.assertEqual(missing, [])

    def test_duplicate_uid_is_caught(self):
        dashboards = [
            ("a.json", {"uid": "same", "title": "Alpha"}),
            ("b.json", {"uid": "same", "title": "Beta"}),
        ]
        collisions, missing = CHECK.uid_title_issues(dashboards)
        self.assertEqual(missing, [])
        self.assertEqual(len(collisions), 1)
        self.assertIn("uid 'same'", collisions[0])

    def test_duplicate_title_is_caught(self):
        dashboards = [
            ("a.json", {"uid": "a", "title": "Same"}),
            ("b.json", {"uid": "b", "title": "Same"}),
        ]
        collisions, missing = CHECK.uid_title_issues(dashboards)
        self.assertEqual(missing, [])
        self.assertEqual(len(collisions), 1)
        self.assertIn("title 'Same'", collisions[0])

    def test_missing_uid_is_caught(self):
        dashboards = [("a.json", {"title": "Alpha"})]
        collisions, missing = CHECK.uid_title_issues(dashboards)
        self.assertEqual(collisions, [])
        self.assertEqual(len(missing), 1)
        self.assertIn("`uid`", missing[0])

    def test_missing_title_is_caught(self):
        dashboards = [("a.json", {"uid": "a"})]
        collisions, missing = CHECK.uid_title_issues(dashboards)
        self.assertEqual(collisions, [])
        self.assertEqual(len(missing), 1)
        self.assertIn("`title`", missing[0])

    def test_blank_uid_counts_as_missing(self):
        dashboards = [("a.json", {"uid": "   ", "title": "Alpha"})]
        collisions, missing = CHECK.uid_title_issues(dashboards)
        self.assertEqual(collisions, [])
        self.assertEqual(len(missing), 1)
        self.assertIn("`uid`", missing[0])


class _FixtureMixin:
    """Write dashboard JSON files into a temp directory for main() runs."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def _write(self, name, dashboard):
        (self.dir / name).write_text(json.dumps(dashboard), encoding="utf-8")

    def _run(self, *flags):
        argv = ["--dashboards-dir", str(self.dir), *flags]
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            return CHECK.main(argv)


class MainEndToEndTests(_FixtureMixin, unittest.TestCase):
    def test_clean_tree_passes(self):
        self._write(
            "ok.json",
            {
                "uid": "ok",
                "title": "OK",
                "panels": [_panel(1, 0, 0, 12, 8), _panel(2, 12, 0, 12, 8)],
            },
        )
        self.assertEqual(self._run(), 0)

    def test_overlap_fails(self):
        self._write(
            "bad.json",
            {
                "uid": "bad",
                "title": "Bad",
                "panels": [_panel(1, 0, 0, 12, 8), _panel(2, 0, 0, 12, 8)],
            },
        )
        self.assertEqual(self._run("--check", "gridpos"), 1)

    def test_duplicate_uid_across_files_fails(self):
        self._write("a.json", {"uid": "dup", "title": "A", "panels": []})
        self._write("b.json", {"uid": "dup", "title": "B", "panels": []})
        self.assertEqual(self._run("--check", "uid-title"), 1)

    def test_empty_dir_fails_loudly(self):
        self.assertEqual(self._run(), 1)

    def test_malformed_json_fails(self):
        (self.dir / "broken.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(self._run(), 1)


if __name__ == "__main__":
    unittest.main()

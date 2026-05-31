#!/usr/bin/env python3
"""Cross-panel / cross-file structural lints for Grafana dashboards.

``promtool`` and the Grafana panel-PromQL lint only check that each panel
expression *parses*. Two structural mistakes parse perfectly clean yet
break the dashboard the moment it is imported:

* **Import-slot collisions** — Grafana keys imports by ``uid`` (and warns /
  overwrites on a title clash), so two dashboard files sharing either one
  means importing both silently leaves only the last one imported. A
  missing ``uid`` is just as bad: Grafana assigns a random one on import,
  so the next import creates a duplicate instead of updating in place.

* **Overlapping panels** — Grafana grid coordinates that overlap make
  Grafana stack one panel on top of another, so a panel is invisible
  until an operator drags it aside. The clean dashboard never trips this,
  so a refactor that inverts the overlap comparison or stops walking row
  children would pass CI and silently stop catching the very bug this
  lint exists to prevent.

This module is the shared, importable backend for both checks. It was
extracted out of inline heredocs in
``.github/workflows/grafana-dashboard-lint.yml`` precisely so the logic
can be unit-tested (see
``apps/common/tests/test_dashboard_layout_check.py``) instead of living
as an untested YAML string. It depends only on the standard library so it
runs in CI with a bare ``python`` — no Django bootstrap, no third-party
packages.

Reproduce locally (from the repo root):

    python jump/backend/ops/check_dashboard_layout.py

Exit code: 0 when every dashboard has a unique uid/title and no
overlapping panels, 1 otherwise (including an empty dashboard directory,
which is a misconfiguration this lint must not silently pass).
"""

from __future__ import annotations

import argparse
import collections
import json
import pathlib
import sys


OPS_DIR = pathlib.Path(__file__).resolve().parent
DEFAULT_DASHBOARD_DIR = OPS_DIR / "grafana"

CHECK_UID_TITLE = "uid-title"
CHECK_GRIDPOS = "gridpos"
ALL_CHECKS = (CHECK_UID_TITLE, CHECK_GRIDPOS)


# ---------------------------------------------------------------------------
# gridPos overlap
# ---------------------------------------------------------------------------
def grid_rect(panel):
    """Return ``(x, y, w, h)`` as ints if the panel carries a complete,
    numeric gridPos, else ``None``.

    A panel without a usable gridPos can't be positioned against its
    siblings here; the other lints own structural validity, so skip rather
    than fail.
    """
    gp = panel.get("gridPos")
    if not isinstance(gp, dict):
        return None
    try:
        x, y, w, h = (gp["x"], gp["y"], gp["w"], gp["h"])
    except (KeyError, TypeError):
        return None
    if not all(
        isinstance(v, (int, float)) and not isinstance(v, bool)
        for v in (x, y, w, h)
    ):
        return None
    return (int(x), int(y), int(w), int(h))


def overlaps(a, b):
    """Half-open rectangle intersection test.

    Two panels that merely share an edge (e.g. one ends at x=8, the next
    starts at x=8) are adjacent, not overlapping. They overlap only when
    their interiors intersect on both axes — which is exactly the case
    Grafana resolves by stacking one panel on top of the other.
    """
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return (
        ax < bx + bw
        and bx < ax + aw
        and ay < by + bh
        and by < ay + ah
    )


def iter_containers(panels, where):
    """Yield ``(where, panels)`` for each grid coordinate space.

    Grafana grid coordinates are relative to the container a panel lives in
    (top level, or the ``panels[]`` of a collapsed row), so a row marker
    and the panels nested under it are NOT in the same coordinate space and
    must not be cross-compared — doing so would invent false overlaps.
    Recurse into row children and yield each level on its own.
    """
    yield where, panels
    for panel in panels or []:
        child = panel.get("panels")
        if child:
            pid = panel.get("id", "?")
            ptitle = panel.get("title", "<untitled>")
            yield f"{where} > row #{pid} {ptitle!r}", child


def panel_overlaps(dashboard):
    """Return one record per overlapping panel pair in ``dashboard``.

    Each record is a dict with ``a``/``b`` (the panel dicts), ``a_rect``/
    ``b_rect`` (the ``(x, y, w, h)`` tuples) and ``where`` (the container
    description). Panels are only ever compared against siblings in the
    same coordinate space.
    """
    results = []
    for where, panels in iter_containers(dashboard.get("panels"), "panels"):
        placed = []
        for panel in panels or []:
            rect = grid_rect(panel)
            if rect is None:
                continue
            placed.append((panel, rect))
        for i in range(len(placed)):
            for j in range(i + 1, len(placed)):
                a_panel, a_rect = placed[i]
                b_panel, b_rect = placed[j]
                if overlaps(a_rect, b_rect):
                    results.append(
                        {
                            "a": a_panel,
                            "b": b_panel,
                            "a_rect": a_rect,
                            "b_rect": b_rect,
                            "where": where,
                        }
                    )
    return results


def _overlap_message(record):
    a, b = record["a"], record["b"]
    a_rect, b_rect = record["a_rect"], record["b_rect"]
    return (
        f"panel #{a.get('id', '?')} {a.get('title', '<untitled>')!r} "
        f"(gridPos x={a_rect[0]} y={a_rect[1]} w={a_rect[2]} h={a_rect[3]}) "
        f"overlaps panel #{b.get('id', '?')} {b.get('title', '<untitled>')!r} "
        f"(gridPos x={b_rect[0]} y={b_rect[1]} w={b_rect[2]} h={b_rect[3]}) "
        f"in {record['where']}"
    )


# ---------------------------------------------------------------------------
# uid / title uniqueness
# ---------------------------------------------------------------------------
def _is_blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def uid_title_issues(dashboards):
    """Inspect ``[(path, dashboard_dict), ...]`` for import-slot problems.

    Returns ``(collisions, missing)`` where both are lists of human-readable
    message strings. ``collisions`` covers a uid or title claimed by more
    than one file; ``missing`` covers a dashboard with no usable uid/title.
    """
    uids = collections.defaultdict(list)
    titles = collections.defaultdict(list)
    missing = []

    for path, dashboard in dashboards:
        uid = dashboard.get("uid")
        if _is_blank(uid):
            missing.append(
                f"{path}: dashboard is missing a top-level `uid`. Set a "
                "stable, unique uid so imports update in place instead of "
                "creating duplicates."
            )
        else:
            uids[uid].append(str(path))

        title = dashboard.get("title")
        if _is_blank(title):
            missing.append(
                f"{path}: dashboard is missing a top-level `title`. Set a "
                "unique title so it is distinguishable in the Grafana "
                "dashboard list."
            )
        else:
            titles[title].append(str(path))

    collisions = []
    for uid, paths in sorted(uids.items()):
        if len(paths) > 1:
            collisions.append(
                f"uid {uid!r} is claimed by {len(paths)} dashboards: "
                + ", ".join(sorted(paths))
            )
    for title, paths in sorted(titles.items()):
        if len(paths) > 1:
            collisions.append(
                f"title {title!r} is claimed by {len(paths)} dashboards: "
                + ", ".join(sorted(paths))
            )
    return collisions, missing


# ---------------------------------------------------------------------------
# loading + CLI
# ---------------------------------------------------------------------------
def load_dashboards(dashboard_dir):
    """Load every ``*.json`` under ``dashboard_dir``.

    Returns ``(dashboards, parse_failures)`` where ``dashboards`` is a list
    of ``(path, dashboard_dict)`` and ``parse_failures`` is a list of
    message strings for files that did not parse. Discovery is sorted so
    the lint order — and any failure output — is deterministic across runs,
    matching the sibling dashboard lints.
    """
    dashboards = []
    parse_failures = []
    for path in sorted(dashboard_dir.glob("*.json")):
        try:
            dashboards.append((path, json.loads(path.read_text())))
        except json.JSONDecodeError as e:
            parse_failures.append(f"{path}: invalid JSON: {e}")
    return dashboards, parse_failures


def _check_uid_title(dashboards):
    collisions, missing = uid_title_issues(dashboards)
    ok = True
    if collisions:
        print(
            "::error::Two or more dashboards claim the same Grafana import "
            "slot. Importing them both silently overwrites the first with "
            "the last — give each a distinct uid and title:",
            file=sys.stderr,
        )
        for c in collisions:
            print(f"::error::{c}", file=sys.stderr)
        ok = False
    for m in missing:
        print(f"::error::{m}", file=sys.stderr)
        ok = False
    if ok:
        print(
            f"All {len(dashboards)} dashboard(s) have a unique uid and title."
        )
    return ok


def _check_gridpos(dashboards):
    ok = True
    offenders = set()
    for path, dashboard in dashboards:
        for record in panel_overlaps(dashboard):
            print(
                f"::error file={path}::{_overlap_message(record)}",
                file=sys.stderr,
            )
            offenders.add(str(path))
            ok = False
    if offenders:
        print(
            "::error::Two or more panels share the same grid slot. Grafana "
            "stacks overlapping panels on top of each other so one is "
            "invisible until an operator drags it aside — give each panel a "
            "non-overlapping gridPos. Offending file(s): "
            + ", ".join(sorted(offenders)),
            file=sys.stderr,
        )
    if ok:
        print(
            f"All {len(dashboards)} dashboard(s) have non-overlapping "
            "panel gridPos."
        )
    return ok


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dashboards-dir",
        type=pathlib.Path,
        default=DEFAULT_DASHBOARD_DIR,
        help="Directory of Grafana dashboard JSON files.",
    )
    parser.add_argument(
        "--check",
        choices=ALL_CHECKS,
        action="append",
        help=(
            "Which structural check(s) to run. Repeatable; defaults to all "
            "checks when omitted so a forgotten flag never silently narrows "
            "coverage."
        ),
    )
    args = parser.parse_args(argv)
    checks = tuple(args.check) if args.check else ALL_CHECKS

    dashboard_dir = args.dashboards_dir
    dashboards, parse_failures = load_dashboards(dashboard_dir)

    if not dashboards and not parse_failures:
        # Fail loudly rather than silently passing — an empty grafana/
        # directory is the exact failure mode these lints exist to prevent
        # recreating.
        print(
            f"::error::No dashboards found under {dashboard_dir}/*.json. "
            "If dashboards were intentionally removed, also remove the "
            "lint; otherwise it would silently pass forever.",
            file=sys.stderr,
        )
        return 1

    for failure in parse_failures:
        # The parse job is the canonical owner of JSON-validity errors;
        # flag it here too so this lint does not crash on a malformed file.
        print(f"::error::{failure}", file=sys.stderr)

    ok = not parse_failures
    if CHECK_UID_TITLE in checks:
        ok = _check_uid_title(dashboards) and ok
    if CHECK_GRIDPOS in checks:
        ok = _check_gridpos(dashboards) and ok

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

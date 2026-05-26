#!/usr/bin/env python3
"""Validate that every alert rule under ``jump/backend/ops/prometheus/``
carries a usable ``runbook`` annotation.

Task #48 fixed two audit alerts whose ``runbook`` annotation pointed at
a placeholder URL that 404'd at 3am. ``check_alert_rule_labels.py``
already enforces that the two *audited* rules have a non-empty
``runbook`` annotation, but it does not protect a future rule added to
any other file in this directory from re-introducing the same class of
bug — a ``REPLACE_ME`` URL, a typo, or a path to a runbook file that
no longer exists on disk.

This check walks every rule file (any ``*.yml`` / ``*.yaml`` with a
top-level ``groups:`` key) under ``jump/backend/ops/prometheus/`` and,
for each alert rule, asserts that:

* the ``runbook`` annotation is present and non-empty,
* it is an ``https://`` URL (``http://`` and other schemes are
  rejected — on-call follows the link from a page, so require https
  so the link resolves outside the office network),
* it does not contain a placeholder marker (``REPLACE_ME`` / ``TODO`` /
  ``FIXME`` / ``XXX``), and
* if it points at a path inside this repo
  (``jump/backend/ops/runbooks/...``, either as a bare path or as a
  GitHub blob URL into this repo), the target file actually exists.

Exit code: 0 on success, 1 on contract violation.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Iterable

import yaml


PROM_DIR = Path(__file__).resolve().parent
# Repo root = .../jump/backend/ops/prometheus -> up 4 = repo root.
REPO_ROOT = PROM_DIR.parent.parent.parent.parent
RUNBOOKS_REL = "jump/backend/ops/runbooks"

PLACEHOLDER_PATTERN = re.compile(r"REPLACE_?ME|TODO|FIXME|XXX", re.IGNORECASE)

# Match GitHub blob URLs that point into this repo, capturing the
# in-repo path. The org/repo segment is matched loosely so a rename of
# the GitHub repo does not silently bypass the check.
_GITHUB_BLOB_RE = re.compile(
    r"^https?://github\.com/[^/]+/[^/]+/blob/[^/]+/(?P<path>.+?)(?:#.*)?$"
)


def _iter_rule_files(directory: Path) -> Iterable[Path]:
    for path in sorted(directory.iterdir()):
        if path.suffix not in {".yml", ".yaml"}:
            continue
        # Mirror the workflow's heuristic: only files with a top-level
        # ``groups:`` key are Prometheus rule files. Other fragments in
        # this directory (scrape_configs, remote_write) have no alerts.
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if re.search(r"(?m)^groups:[ \t]*$", text):
            yield path


def _iter_alert_rules(path: Path) -> Iterable[tuple[str, dict]]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    for group in doc.get("groups") or []:
        for rule in group.get("rules") or []:
            name = rule.get("alert")
            if name:
                yield name, rule


def _resolve_repo_path(runbook: str) -> str | None:
    """Return an in-repo relative path if ``runbook`` points inside this
    repo's runbooks directory, else ``None``.
    """
    stripped = runbook.strip()
    m = _GITHUB_BLOB_RE.match(stripped)
    if m:
        candidate = m.group("path")
    elif stripped.startswith(RUNBOOKS_REL):
        candidate = stripped
    else:
        return None
    # Drop any URL fragment / query that slipped through.
    candidate = candidate.split("#", 1)[0].split("?", 1)[0]
    if candidate.startswith(RUNBOOKS_REL):
        return candidate
    return None


def check(directory: Path = PROM_DIR) -> list[str]:
    errors: list[str] = []
    rule_files = list(_iter_rule_files(directory))
    if not rule_files:
        errors.append(
            f"No Prometheus rule files (top-level 'groups:') found under "
            f"{directory}. Expected at least one."
        )
        return errors

    for path in rule_files:
        try:
            rel = path.relative_to(REPO_ROOT)
        except ValueError:
            rel = path
        for alertname, rule in _iter_alert_rules(path):
            annotations = rule.get("annotations") or {}
            runbook = annotations.get("runbook")
            if runbook is None or (
                isinstance(runbook, str) and runbook.strip() == ""
            ):
                errors.append(
                    f"{rel}: alert {alertname!r} is missing a non-empty "
                    f"'runbook' annotation. On-call needs a link to "
                    f"remediation when this fires."
                )
                continue
            if not isinstance(runbook, str):
                errors.append(
                    f"{rel}: alert {alertname!r} has a non-string "
                    f"'runbook' annotation ({type(runbook).__name__}). "
                    f"Expected an https:// URL."
                )
                continue
            if not runbook.strip().lower().startswith("https://"):
                errors.append(
                    f"{rel}: alert {alertname!r} has 'runbook' URL "
                    f"{runbook!r}, which is not an https:// URL. "
                    f"On-call follows this link from a page; require "
                    f"https so the link resolves outside the office "
                    f"network."
                )
                continue
            if PLACEHOLDER_PATTERN.search(runbook):
                errors.append(
                    f"{rel}: alert {alertname!r} has a placeholder "
                    f"'runbook' annotation ({runbook!r}). Replace it "
                    f"with a real URL before merging — a placeholder "
                    f"will 404 when on-call clicks it at 3am."
                )
                continue
            repo_path = _resolve_repo_path(runbook)
            if repo_path is not None:
                target = REPO_ROOT / repo_path
                if not target.is_file():
                    errors.append(
                        f"{rel}: alert {alertname!r} runbook points at "
                        f"{repo_path!r} which does not exist on disk. "
                        f"Either restore the file or update the "
                        f"annotation to the new location."
                    )
    return errors


def main() -> int:
    errors = check()
    if errors:
        sys.stderr.write(
            "Alert runbook annotation check failed:\n"
            + "".join(f"  - {e}\n" for e in errors)
        )
        return 1
    print(
        "OK: every alert rule under jump/backend/ops/prometheus/ has a "
        "non-placeholder 'runbook' annotation, and every in-repo runbook "
        "path resolves to a file on disk."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

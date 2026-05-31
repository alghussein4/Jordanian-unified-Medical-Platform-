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
  GitHub blob URL into this repo), the target file actually exists, and
* if such an in-repo URL carries a ``#anchor`` fragment, a markdown
  heading whose GitHub-style slug matches that anchor actually exists
  in the target file — so on-call doesn't land on the runbook only to
  find the linked section was renamed or deleted out from under them.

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
# in-repo path and any trailing ``#anchor`` fragment separately. The
# org/repo segment is matched loosely so a rename of the GitHub repo
# does not silently bypass the check.
_GITHUB_BLOB_RE = re.compile(
    r"^https?://github\.com/[^/]+/[^/]+/blob/[^/]+/(?P<path>.+?)"
    r"(?:#(?P<anchor>.*))?$"
)

# Markdown ATX heading (``#`` .. ``######`` followed by text). Trailing
# ``#`` characters (closing ATX form) are stripped when slugifying.
_HEADING_RE = re.compile(r"(?m)^(?P<hashes>#{1,6})[ \t]+(?P<title>.+?)[ \t]*$")

# A fenced code block opener/closer (``` or ~~~). Lines inside a fence
# that happen to start with ``#`` are comments/queries, not headings.
_FENCE_RE = re.compile(r"^[ \t]*(?P<fence>`{3,}|~{3,})")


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


def _resolve_repo_path(runbook: str) -> tuple[str | None, str | None]:
    """Resolve a runbook URL that points inside this repo's runbooks
    directory.

    Returns ``(relative_path, anchor)`` where ``relative_path`` is the
    in-repo path and ``anchor`` is the lower-cased ``#fragment`` slug
    (without the leading ``#``) or ``None`` if the URL had no fragment.
    Returns ``(None, None)`` when the URL does not point inside the repo.
    """
    stripped = runbook.strip()
    m = _GITHUB_BLOB_RE.match(stripped)
    if m:
        candidate = m.group("path")
        anchor = m.group("anchor")
    elif stripped.startswith(RUNBOOKS_REL):
        candidate, _, anchor = stripped.partition("#")
        anchor = anchor or None
    else:
        return None, None
    # Drop any query string and (for the GitHub case) a fragment that
    # slipped into the captured path group.
    candidate, _, frag = candidate.partition("#")
    if frag and anchor is None:
        anchor = frag
    candidate = candidate.split("?", 1)[0]
    if anchor is not None:
        anchor = anchor.split("?", 1)[0].strip().lower() or None
    if candidate.startswith(RUNBOOKS_REL):
        return candidate, anchor
    return None, None


def _slugify_heading(title: str) -> str:
    """Turn a markdown heading's text into a GitHub-style anchor slug.

    Mirrors GitHub's algorithm closely enough for our runbooks:
    lower-case, drop inline-code backticks, strip every character that
    is not a word character / space / hyphen, then turn runs of
    whitespace into single hyphens.
    """
    text = title.strip().lower().replace("`", "")
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"\s+", "-", text)
    return text


def _heading_slugs(text: str) -> set[str]:
    """Return the set of GitHub-style anchor slugs for every ATX heading
    in ``text`` (fenced code blocks are ignored), including the ``-1`` /
    ``-2`` suffixes GitHub appends to duplicate slugs.
    """
    slugs: set[str] = set()
    counts: dict[str, int] = {}
    fence: str | None = None
    for line in text.splitlines():
        fence_match = _FENCE_RE.match(line)
        if fence_match:
            marker = fence_match.group("fence")[0]
            if fence is None:
                fence = marker
            elif marker == fence and line.strip().startswith(fence * 3):
                fence = None
            continue
        if fence is not None:
            continue
        heading = _HEADING_RE.match(line)
        if not heading:
            continue
        # Strip optional closing-ATX trailing hashes before slugifying.
        raw_title = re.sub(r"[ \t]+#+[ \t]*$", "", heading.group("title"))
        slug = _slugify_heading(raw_title)
        if not slug:
            continue
        if slug in counts:
            counts[slug] += 1
            slugs.add(f"{slug}-{counts[slug]}")
        else:
            counts[slug] = 0
            slugs.add(slug)
    return slugs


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
            repo_path, anchor = _resolve_repo_path(runbook)
            if repo_path is not None:
                target = REPO_ROOT / repo_path
                if not target.is_file():
                    errors.append(
                        f"{rel}: alert {alertname!r} runbook points at "
                        f"{repo_path!r} which does not exist on disk. "
                        f"Either restore the file or update the "
                        f"annotation to the new location."
                    )
                elif anchor is not None:
                    slugs = _heading_slugs(
                        target.read_text(encoding="utf-8")
                    )
                    if anchor not in slugs:
                        errors.append(
                            f"{rel}: alert {alertname!r} runbook points at "
                            f"{repo_path}#{anchor} but {repo_path!r} has no "
                            f"heading matching #{anchor}. Either restore the "
                            f"heading or update the annotation's anchor — "
                            f"on-call would land on the file but miss the "
                            f"section."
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
        "non-placeholder 'runbook' annotation, every in-repo runbook "
        "path resolves to a file on disk, and every '#anchor' resolves "
        "to a matching markdown heading."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

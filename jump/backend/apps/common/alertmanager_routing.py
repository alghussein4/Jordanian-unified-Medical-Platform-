"""Alertmanager route-tree simulator.

A small, dependency-free reimplementation of Alertmanager's routing
semantics, used to assert at runtime that the staging Alertmanager
would dispatch the page-severity audit canary
(``action="canary.page"``) to the drill-channel receiver — never to
the real on-call pager.

Why this exists separately from the canary task itself
======================================================

The canary task (``run_audit_alert_page_canary``) deliberately fires a
``severity="page"`` alert nightly in staging at 04:17 UTC. Routing for
that alert to the drill channel is verified once, by hand, when the
Beat entry is first enabled (see ``ops/README.md`` → "Staging canary"
→ "Routing verification"). Any LATER staging Alertmanager route
refactor that accidentally drops the ``action=~"canary\\..*"``
carve-out would silently start paging the real on-call rotation every
night with no warning until someone got woken up. This module powers
the regression check that catches that drift.

What it implements
==================

Enough of Alertmanager's route-matching semantics to resolve a label
set against a parsed config dict:

- ``match`` (legacy equality dict)
- ``match_re`` (legacy regex dict)
- ``matchers`` (modern matcher strings: ``=``, ``!=``, ``=~``, ``!~``)
- nested ``routes`` (depth-first, in declaration order)
- ``continue`` (default ``False``)
- inherited ``receiver`` from the parent when a child does not set one

What it does NOT implement
==========================

Anything that does not affect *which receiver* a single alert lands
in: grouping (``group_by``/``group_wait``/etc.), inhibition rules,
mutes/time intervals, silences. The canary check only cares about the
receiver, so faithfully simulating dispatch is enough and avoids
shipping a half-baked clone of every Alertmanager feature.
"""

from __future__ import annotations

import dataclasses
import re
from typing import Any, Iterable, Mapping


# Matcher string grammar (Alertmanager "matchers" list):
#   <name> <op> <value>
# where <op> is one of  =  !=  =~  !~
# and <value> is either a bare token (no whitespace, no comma, no
# quotes) or a double-quoted string with backslash escapes.
#
# We deliberately accept the common shapes the staging config is
# expected to use rather than every corner of the upstream grammar:
# unquoted names, optional whitespace around the operator, and
# either bare or double-quoted values.
_MATCHER_RE = re.compile(
    r"""
    ^\s*
    (?P<name>[a-zA-Z_][a-zA-Z0-9_]*)
    \s*
    (?P<op>=~|!~|!=|=)
    \s*
    (?:
        "(?P<qvalue>(?:[^"\\]|\\.)*)"
      | (?P<bvalue>[^\s,"]+)
    )
    \s*$
    """,
    re.VERBOSE,
)


@dataclasses.dataclass(frozen=True)
class _Matcher:
    name: str
    op: str  # one of "=", "!=", "=~", "!~"
    value: str
    # Pre-compiled for the regex operators. ``None`` for equality ops.
    pattern: re.Pattern[str] | None = None

    def matches(self, labels: Mapping[str, str]) -> bool:
        actual = labels.get(self.name, "")
        if self.op == "=":
            return actual == self.value
        if self.op == "!=":
            return actual != self.value
        # Alertmanager regex matchers are fully anchored
        # (i.e. ``^pattern$``), matching the whole label value.
        assert self.pattern is not None  # for type-checkers
        if self.op == "=~":
            return self.pattern.fullmatch(actual) is not None
        if self.op == "!~":
            return self.pattern.fullmatch(actual) is None
        raise ValueError(f"unknown matcher operator: {self.op!r}")


def _parse_matcher_string(raw: str) -> _Matcher:
    m = _MATCHER_RE.match(raw)
    if not m:
        # Callers in _dispatch wrap this with the offending route's
        # location (index + source line) before it escapes — see the
        # try/except around _route_matches there. The bare message
        # below is what gets quoted into that wrapped ValueError.
        raise ValueError(f"could not parse matcher string: {raw!r}")
    op = m.group("op")
    if m.group("qvalue") is not None:
        # Undo backslash escapes inside double-quoted values.
        value = re.sub(r"\\(.)", r"\1", m.group("qvalue"))
    else:
        value = m.group("bvalue")
    pattern = re.compile(value) if op in ("=~", "!~") else None
    return _Matcher(name=m.group("name"), op=op, value=value, pattern=pattern)


def _matchers_for_route(route: Mapping[str, Any]) -> list[_Matcher]:
    """Collect every matcher form a single route can carry."""
    out: list[_Matcher] = []
    for name, value in (route.get("match") or {}).items():
        out.append(_Matcher(name=str(name), op="=", value=str(value)))
    for name, value in (route.get("match_re") or {}).items():
        pat = re.compile(str(value))
        out.append(_Matcher(name=str(name), op="=~", value=str(value), pattern=pat))
    for raw in route.get("matchers") or []:
        out.append(_parse_matcher_string(str(raw)))
    return out


def _render_route_matchers(route: Mapping[str, Any]) -> tuple[str, ...]:
    """Render every matcher on a single route as canonical strings.

    Used to build the matched-route path surfaced in the drill-channel
    failure message and the worker log line — on-call needs to see
    *which* matchers on each step were satisfied so they can jump
    straight to the offending route in the staging Alertmanager
    config instead of bisecting it by hand at 02:17 UTC. ``match``
    and ``match_re`` are normalised into the modern matcher-string
    form (``name="value"`` / ``name=~"value"``) so a path reads the
    same regardless of which legacy form the config happens to use.
    """
    out: list[str] = []
    for name, value in (route.get("match") or {}).items():
        out.append(f'{name}="{value}"')
    for name, value in (route.get("match_re") or {}).items():
        out.append(f'{name}=~"{value}"')
    for raw in route.get("matchers") or []:
        out.append(str(raw))
    return tuple(out)


def _route_matches(route: Mapping[str, Any], labels: Mapping[str, str]) -> bool:
    return all(m.matches(labels) for m in _matchers_for_route(route))


def _route_line(route: Mapping[str, Any]) -> int | None:
    """Return the 1-indexed source line of ``route``'s YAML mapping.

    Recovers the line from the ``__line__`` attribute attached by
    :func:`load_config_with_lines` (a ``dict`` subclass instance).
    Returns ``None`` for plain dicts that were built programmatically
    or parsed with the stock ``yaml.safe_load`` — render_path then
    drops the ``@ L<n>`` annotation entirely rather than emitting a
    misleading line number.
    """
    return getattr(route, "__line__", None)


def _route_location(route: Mapping[str, Any], index: int | None) -> str:
    """Render an offending route's location for use in ``ValueError`` messages.

    Mirrors the head shape used by :meth:`Dispatch.render_path` so a
    malformed-config error message reads in the same vocabulary as a
    matched-route path: ``routes[2] @ L42`` for a child, ``root route
    @ L2`` for the top-level route, with the ``@ L<n>`` suffix
    dropped when no source line is recoverable (plain dicts built in
    Python). The point is the same as the line annotation on
    successful dispatches — let on-call jump straight to the
    offending route in the staging Alertmanager config instead of
    counting routes from the top.
    """
    head = "root route" if index is None else f"routes[{index}]"
    line = _route_line(route)
    if line is not None:
        head += f" @ L{line}"
    return head


@dataclasses.dataclass(frozen=True)
class MatchedRouteStep:
    """One node on the path the route-tree walk took to a receiver.

    ``index`` is the position of this route in its parent's ``routes``
    list, or ``None`` for the top-level route. ``matchers`` is the
    canonical-form matcher strings on this route (empty tuple for the
    root, which has no matchers). ``receiver`` is the *effective*
    receiver at this step — the route's own ``receiver`` if set,
    otherwise the receiver inherited from the parent. ``line`` is the
    1-indexed source line number of this route's mapping in the
    original YAML, when the config was loaded via
    :func:`load_config_with_lines`; ``None`` when the config came
    from a plain dict (tests, programmatic callers) and no line info
    is available. Surfaced via :meth:`Dispatch.render_path` so on-call
    can jump straight to the offending line in their editor instead
    of counting routes from the top of the staging Alertmanager
    config — fine for a 50-line file, painful once nested routes and
    ``continue: true`` blocks pile up.
    """

    index: int | None
    matchers: tuple[str, ...]
    receiver: str
    line: int | None = None


@dataclasses.dataclass(frozen=True)
class Dispatch:
    """A single receiver Alertmanager would dispatch to, plus the path
    the route-tree walk took to reach it.

    ``path`` always starts with the root step and ends with the step
    whose ``receiver`` matches ``receiver``. Rendered via
    ``render_path()`` for the drill-channel message and the worker log
    line so on-call can open the offending route in the staging
    Alertmanager config directly instead of re-running the UI's
    "test matching tree" bisector.
    """

    receiver: str
    path: tuple[MatchedRouteStep, ...]

    def render_path(self) -> str:
        parts: list[str] = []
        for step in self.path:
            head = "route" if step.index is None else f"routes[{step.index}]"
            # ``@ L<n>`` is included whenever the loader recovered a
            # source line for this node (i.e. the config came through
            # ``load_config_with_lines``). On-call counts routes by
            # hand from the top of the staging Alertmanager config
            # otherwise, which gets painful fast with nested routes
            # and ``continue: true`` blocks.
            if step.line is not None:
                head += f" @ L{step.line}"
            if step.matchers:
                head += f" ({', '.join(step.matchers)})"
            parts.append(head)
        parts.append(f"receiver={self.receiver}")
        return " → ".join(parts)


def resolve_receivers(
    config: Mapping[str, Any], labels: Mapping[str, str]
) -> list[str]:
    """Return the receivers Alertmanager would dispatch ``labels`` to.

    Thin wrapper over :func:`resolve_dispatch` that drops the matched
    paths. See that function's docstring for the dispatch-ordering
    contract (which also applies here).
    """
    return [d.receiver for d in resolve_dispatch(config, labels)]


def _declared_receiver_names(config: Mapping[str, Any]) -> frozenset[str]:
    """Collect the set of receiver names declared at the config's top level.

    Used by :func:`resolve_dispatch` to cross-check every resolved
    receiver name against the config's ``receivers:`` list. A typo
    like ``receiver: drill-chanel`` on an otherwise valid route would
    otherwise resolve silently here and only fail much later, at the
    canary's "wrong receiver" stage, with a message that doesn't say
    "this receiver name isn't declared anywhere" — leaving on-call to
    grep ``receivers:`` by hand to discover that.

    Non-mapping entries and entries without a string ``name`` are
    skipped rather than raised on: they're a separate malformation
    that this helper is not the right place to police, and we'd
    rather still validate the names we can see than fail closed on
    the whole config because of one unrelated typo.
    """
    out: set[str] = set()
    for entry in config.get("receivers") or []:
        if not isinstance(entry, Mapping):
            continue
        name = entry.get("name")
        if isinstance(name, str):
            out.add(name)
    return frozenset(out)


def resolve_dispatch(
    config: Mapping[str, Any], labels: Mapping[str, str]
) -> list[Dispatch]:
    """Return the dispatches Alertmanager would produce for ``labels``.

    ``config`` is a parsed Alertmanager config (top-level keys
    ``route``, ``receivers``, etc., as produced by
    ``yaml.safe_load`` of ``alertmanager.yml`` or of the
    ``config.original`` string returned by ``/api/v2/status``).

    The list is returned in dispatch order. The first entry is the
    receiver the alert primarily lands in; additional entries appear
    when a matched route has ``continue: true`` and a later sibling
    also matches. The canary check treats *every* returned receiver
    as a dispatch target — a ``continue: true`` route that hands the
    canary off to the drill channel does NOT help if a later sibling
    still forwards it to the real pager.

    Each :class:`Dispatch` carries the matched-route ``path`` from the
    root down to the step that produced its ``receiver``, so callers
    can surface *which* route in the config was responsible instead
    of just reporting the resolved receiver name.
    """
    root = config.get("route")
    if not root:
        raise ValueError(
            "Alertmanager config has no top-level 'route' block; cannot resolve receivers."
        )
    own_receiver = root.get("receiver")
    if not own_receiver:
        # Top-level route is required by Alertmanager to set a receiver;
        # a config without one is malformed and we should not silently
        # paper over it. Include the root mapping's source line (when
        # available) so on-call can jump straight to it instead of
        # eyeballing the top of the config to find the missing key.
        raise ValueError(
            f"Alertmanager top-level route at {_route_location(root, None)} "
            "has no receiver; config is malformed."
        )
    known_receivers = _declared_receiver_names(config)
    # Only cross-check when the config actually declares a
    # ``receivers:`` list. A config with no receivers section at all
    # is a different kind of malformation (and is also what most
    # programmatic/test callers pass in — they care about route-tree
    # traversal only); failing closed on it here would convert every
    # existing route-only test into a noisy receiver-name failure
    # without surfacing the typo this check is meant to catch.
    if known_receivers and own_receiver not in known_receivers:
        # Cross-check the resolved receiver name against the config's
        # top-level ``receivers:`` list. A typo here (e.g.
        # ``receiver: drill-chanel``) would otherwise resolve silently
        # and only surface much later, at the canary's "wrong receiver"
        # stage, with a message that doesn't say "this name isn't
        # declared anywhere" — leaving on-call to grep ``receivers:``
        # by hand. Name the offender by location + receiver name so
        # they can jump straight to the typo.
        raise ValueError(
            f"Alertmanager top-level route at {_route_location(root, None)} "
            f"references receiver {own_receiver!r}, which is not declared "
            f"in the config's top-level 'receivers:' list; config is malformed."
        )
    root_step = MatchedRouteStep(
        index=None,
        matchers=_render_route_matchers(root),
        receiver=own_receiver,
        line=_route_line(root),
    )
    return _dispatch(
        root,
        labels,
        inherited_receiver=None,
        prefix=(root_step,),
        route_index=None,
        known_receivers=known_receivers,
    )


def _dispatch(
    route: Mapping[str, Any],
    labels: Mapping[str, str],
    inherited_receiver: str | None,
    prefix: tuple[MatchedRouteStep, ...],
    route_index: int | None,
    known_receivers: frozenset[str] = frozenset(),
) -> list[Dispatch]:
    own_receiver = route.get("receiver") or inherited_receiver
    if own_receiver is None:
        # A non-root route with no receiver and no inherited one is
        # malformed; fail loudly rather than silently papering over it.
        # Include the offending route's index in its parent's
        # ``routes`` list and its source line (when available) so
        # on-call doesn't have to repeat the "count routes from the
        # top" exercise that the line-number annotation on successful
        # dispatches was meant to eliminate.
        raise ValueError(
            f"Alertmanager route at {_route_location(route, route_index)} "
            "has no receiver and no inherited receiver; config is malformed."
        )

    matched: list[Dispatch] = []
    for idx, child in enumerate(route.get("routes") or []):
        try:
            is_match = _route_matches(child, labels)
        except ValueError as exc:
            # _parse_matcher_string (and friends) raise bare
            # ValueErrors with no route context — wrap them here with
            # the offending child's location so the drill-channel
            # message points at the exact route that needs editing,
            # not just "some matcher somewhere is unparseable".
            raise ValueError(
                f"Alertmanager route at {_route_location(child, idx)} "
                f"has an unparseable matcher: {exc}"
            ) from exc
        if not is_match:
            continue
        child_receiver = child.get("receiver") or own_receiver
        # Cross-check any receiver this child declares itself against
        # the config's top-level ``receivers:`` list. Inherited
        # receivers were already validated at the level they were
        # declared, so we only check when the child sets ``receiver``
        # locally — that's where a typo like ``drill-chanel`` would
        # silently resolve and only blow up much later at the
        # canary's "wrong receiver" stage. Name the offender by
        # location + receiver name so on-call doesn't have to grep
        # ``receivers:`` by hand to discover the typo.
        own_child_receiver = child.get("receiver")
        if (
            own_child_receiver
            and known_receivers
            and own_child_receiver not in known_receivers
        ):
            raise ValueError(
                f"Alertmanager route at {_route_location(child, idx)} "
                f"references receiver {own_child_receiver!r}, which is not "
                f"declared in the config's top-level 'receivers:' list; "
                f"config is malformed."
            )
        child_step = MatchedRouteStep(
            index=idx,
            matchers=_render_route_matchers(child),
            receiver=child_receiver,
            line=_route_line(child),
        )
        matched.extend(
            _dispatch(
                child,
                labels,
                inherited_receiver=own_receiver,
                prefix=prefix + (child_step,),
                route_index=idx,
                known_receivers=known_receivers,
            )
        )
        if not bool(child.get("continue", False)):
            return matched

    if matched:
        return matched
    # No child matched — this route itself is the dispatch target.
    return [Dispatch(receiver=own_receiver, path=prefix)]


# ── Canary-specific helpers ──────────────────────────────────────────────

# The label sets the canaries emit. Mirror ``_PAGE_CANARY`` and
# ``_WARNING_CANARY`` in ``apps/common/tasks.py`` and the matching rules
# in ``ops/prometheus/audit_alerts.yml``. Kept here (rather than imported)
# so the routing check stays independent of the canary task module — a
# bug in tasks.py must not be able to silently weaken the routing
# assertion.
PAGE_CANARY_ALERT_LABELS: dict[str, str] = {
    "alertname": "AuditRecordFailuresPage",
    "severity": "page",
    "action": "canary.page",
    "entity_type": "CanaryEntity",
    "service": "jump-backend",
    "component": "audit-trail",
}

WARNING_CANARY_ALERT_LABELS: dict[str, str] = {
    "alertname": "AuditRecordFailuresWarning",
    "severity": "warning",
    "action": "canary.warning",
    "entity_type": "CanaryEntity",
    "service": "jump-backend",
    "component": "audit-trail",
}

def _target_matchers_for_inhibit_rule(rule: Mapping[str, Any]) -> list[_Matcher]:
    """Collect the target-side matchers of an Alertmanager inhibit rule.

    Inhibit rules carry source matchers (the alert that, when firing,
    silences others) and target matchers (the alerts that get silenced).
    For the canary check we only care about the target side: if the
    canary labels match an inhibit rule's target, the canary is
    silenceable and the appear-phase poll would see no active alert.
    """
    out: list[_Matcher] = []
    for name, value in (rule.get("target_match") or {}).items():
        out.append(_Matcher(name=str(name), op="=", value=str(value)))
    for name, value in (rule.get("target_match_re") or {}).items():
        pat = re.compile(str(value))
        out.append(_Matcher(name=str(name), op="=~", value=str(value), pattern=pat))
    for raw in rule.get("target_matchers") or []:
        out.append(_parse_matcher_string(str(raw)))
    return out


def find_inhibiting_rules(
    config: Mapping[str, Any], labels: Mapping[str, str]
) -> list[Mapping[str, Any]]:
    """Return inhibit_rules whose target matchers would match ``labels``.

    An empty target-matcher set is treated as "does NOT match" rather
    than "matches everything" — a rule with no target restrictions is
    almost certainly a config mistake, not a deliberate global silence,
    and silently reporting every canary as inhibited would drown the
    real signal. The simulator surfaces the malformed rule via
    ``resolve_receivers`` instead.
    """
    inhibiting: list[Mapping[str, Any]] = []
    for raw in config.get("inhibit_rules") or []:
        matchers = _target_matchers_for_inhibit_rule(raw)
        if matchers and all(m.matches(labels) for m in matchers):
            inhibiting.append(raw)
    return inhibiting


def check_canary_routing(
    config: Mapping[str, Any],
    *,
    labels: Mapping[str, str],
    action_label: str,
    expected_receiver: str,
) -> tuple[bool, list[Dispatch], str]:
    """Resolve a canary's routing against ``config`` and check inhibitions.

    Generic over both canaries (page and warning). Returns
    ``(ok, dispatches, detail)``:

    - ``ok`` is True iff (a) no inhibit rule's target would match the
      canary labels (i.e. the canary cannot be silenced by another
      firing alert) AND (b) every dispatched receiver equals
      ``expected_receiver``. A single stray non-drill receiver
      forwarded via ``continue: true`` is a failure even if the drill
      receiver is also in the list — Alertmanager would still dispatch
      to whatever else matched.
    - ``dispatches`` is the dispatch-order list from
      :func:`resolve_dispatch`. Each entry carries both the resolved
      receiver and the matched-route path so callers can surface
      *which* route in the config was responsible without re-walking
      the tree themselves. Empty list when an inhibit rule short-
      circuits the check.
    - ``detail`` names the canary action label and the routing file /
      AM config endpoint surface so the on-call reader knows exactly
      which carve-out drifted, not just "Alertmanager broke". When
      ``ok`` is False the detail includes the rendered matched-route
      path(s) so the worker log line (which logs ``detail`` verbatim)
      is sufficient to locate the offending route without opening
      Alertmanager's UI.
    """
    inhibiting = find_inhibiting_rules(config, labels)
    if inhibiting:
        return (
            False,
            [],
            f"Alertmanager inhibit_rules would silence the "
            f"action={action_label!r} canary: {inhibiting!r}. The "
            f"appear-phase poll would see no active alert and report "
            f"\"did not appear\" — fix the inhibit rule (or exclude the "
            f"canary action label from its target_match*) in the "
            f"staging Alertmanager config.",
        )

    dispatches = resolve_dispatch(config, labels)
    if not dispatches:
        return (
            False,
            dispatches,
            f"Alertmanager routing resolved to no receivers for the "
            f"action={action_label!r} canary labels — config is malformed.",
        )

    receiver_names = [d.receiver for d in dispatches]
    bad = [r for r in receiver_names if r != expected_receiver]
    if not bad:
        return True, dispatches, ""
    rendered_paths = "; ".join(d.render_path() for d in dispatches)
    return (
        False,
        dispatches,
        f"Alertmanager would dispatch the action={action_label!r} "
        f"canary to {receiver_names!r} but expected only "
        f"{expected_receiver!r}. Matched route(s): {rendered_paths}. "
        f"The action=~\"canary\\..*\" carve-out in the staging "
        f"Alertmanager routing config has likely been dropped or "
        f"reordered; the canary will be misrouted (and may page the "
        f"real on-call rotation) if this is not fixed.",
    )


def check_page_canary_routing(
    config: Mapping[str, Any], expected_receiver: str
) -> tuple[bool, list[Dispatch], str]:
    """Backward-compatible wrapper for the page-canary routing check.

    Delegates to :func:`check_canary_routing` with the page canary's
    labels and action label.
    """
    return check_canary_routing(
        config,
        labels=PAGE_CANARY_ALERT_LABELS,
        action_label=PAGE_CANARY_ALERT_LABELS["action"],
        expected_receiver=expected_receiver,
    )


def check_warning_canary_routing(
    config: Mapping[str, Any], expected_receiver: str
) -> tuple[bool, list[Dispatch], str]:
    """Warning-canary counterpart of :func:`check_page_canary_routing`."""
    return check_canary_routing(
        config,
        labels=WARNING_CANARY_ALERT_LABELS,
        action_label=WARNING_CANARY_ALERT_LABELS["action"],
        expected_receiver=expected_receiver,
    )


# ── YAML loader that preserves source line numbers ──────────────────────
#
# Stock ``yaml.safe_load`` discards source locations, so a path rendered
# from its output can only report ``routes[N]`` indices — leaving on-call
# to count routes from the top of the staging Alertmanager config to
# locate the offending one. ``load_config_with_lines`` returns the same
# nested-dict structure but tags every mapping with a 1-indexed
# ``__line__`` attribute (recovered by :func:`_route_line`) so
# :meth:`Dispatch.render_path` can emit ``routes[0] @ L42 …``.
#
# Implementation note: we attach the line as an *attribute* on a ``dict``
# subclass rather than as an extra key. Storing it as a key would leak
# into ``route.get("match")`` / ``route.get("matchers")`` traversals (the
# inner ``match:`` dict would also carry a ``__line__`` key and start
# matching alerts on a synthetic label), which would silently weaken the
# whole routing assertion.


_LINE_LOADER: Any = None


def _build_line_loader() -> Any:
    global _LINE_LOADER
    if _LINE_LOADER is not None:
        return _LINE_LOADER
    import yaml

    class _LinedDict(dict):  # type: ignore[type-arg]
        pass

    class _LineLoader(yaml.SafeLoader):
        pass

    def _construct_mapping(loader: Any, node: Any) -> _LinedDict:
        loader.flatten_mapping(node)
        pairs = loader.construct_pairs(node, deep=True)
        result = _LinedDict(pairs)
        # ``start_mark.line`` is 0-indexed; editors and ops runbooks
        # speak 1-indexed line numbers, so normalise here.
        result.__line__ = node.start_mark.line + 1  # type: ignore[attr-defined]
        return result

    _LineLoader.add_constructor(
        yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
        _construct_mapping,
    )
    _LINE_LOADER = _LineLoader
    return _LineLoader


def load_config_with_lines(raw_yaml: str) -> Any:
    """Parse an Alertmanager YAML config, tagging mappings with line info.

    Returns the same nested-dict structure as ``yaml.safe_load`` but
    every mapping carries a ``__line__`` attribute pointing at the
    1-indexed source line of its first key. Used by the routing check
    so :meth:`Dispatch.render_path` can surface line numbers alongside
    route indices — see :class:`MatchedRouteStep`. Safe to call on any
    YAML the stock SafeLoader would accept (it is a SafeLoader
    subclass with only the default-mapping constructor overridden).
    """
    import yaml

    return yaml.load(raw_yaml, Loader=_build_line_loader())


__all__ = [
    "Dispatch",
    "MatchedRouteStep",
    "PAGE_CANARY_ALERT_LABELS",
    "WARNING_CANARY_ALERT_LABELS",
    "check_canary_routing",
    "check_page_canary_routing",
    "check_warning_canary_routing",
    "find_inhibiting_rules",
    "load_config_with_lines",
    "resolve_dispatch",
    "resolve_receivers",
]

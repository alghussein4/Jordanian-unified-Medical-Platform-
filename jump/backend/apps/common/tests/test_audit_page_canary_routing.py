"""Tests for the staging page-canary routing regression check.

The page canary fires a severity="page" alert nightly at 04:17 UTC in
staging. Routing for that alert to the drill channel is verified once
by hand when the Beat entry is first enabled. The check covered here
(``apps.common.tasks.check_audit_page_canary_routing``, backed by
``apps.common.alertmanager_routing``) catches the regression where a
later Alertmanager route refactor silently drops the
``action=~"canary\\..*"`` carve-out and would otherwise start paging
the real on-call rotation. The tests below pin both the routing
simulator's correctness and the failure-reporting wiring.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import yaml
from django.test import SimpleTestCase, override_settings

# The routing-check tasks stamp per-action last-success entries into the
# Django cache via ``_record_routing_check_success``. In prod / staging
# that backend is Redis; in tests we swap to local-memory so the suite
# doesn't depend on a live Redis instance — same shape as
# test_staging_alertmanager_probe.
_LOCMEM_CACHE = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "audit-page-canary-routing-tests",
    }
}

from apps.common import alertmanager_routing, tasks
from apps.common.alertmanager_routing import (
    PAGE_CANARY_ALERT_LABELS,
    WARNING_CANARY_ALERT_LABELS,
    Dispatch,
    check_canary_routing,
    check_page_canary_routing,
    check_warning_canary_routing,
    find_inhibiting_rules,
    resolve_dispatch,
    resolve_receivers,
)


def _config_with_carve_out():
    """Realistic staging config: severity=page → pager, except the
    action=~"canary\\..*" carve-out routes to the drill channel."""
    return {
        "route": {
            "receiver": "default",
            "routes": [
                {
                    "matchers": ['action=~"canary\\..*"'],
                    "receiver": "drill-channel",
                },
                {
                    "match": {"severity": "page"},
                    "receiver": "oncall-pager",
                },
            ],
        }
    }


def _config_without_carve_out():
    """Same config with the canary carve-out removed — the exact
    regression the check exists to catch."""
    return {
        "route": {
            "receiver": "default",
            "routes": [
                {
                    "match": {"severity": "page"},
                    "receiver": "oncall-pager",
                },
            ],
        }
    }


class AlertmanagerRoutingSimulatorTests(SimpleTestCase):
    """Unit tests for the route-tree simulator."""

    def test_carve_out_routes_canary_to_drill_channel(self):
        receivers = resolve_receivers(
            _config_with_carve_out(), PAGE_CANARY_ALERT_LABELS
        )
        self.assertEqual(receivers, ["drill-channel"])

    def test_dropped_carve_out_routes_canary_to_oncall_pager(self):
        receivers = resolve_receivers(
            _config_without_carve_out(), PAGE_CANARY_ALERT_LABELS
        )
        # This is the exact failure mode the check exists to catch.
        self.assertEqual(receivers, ["oncall-pager"])

    def test_reordered_carve_out_still_routes_canary_to_pager(self):
        """A carve-out placed AFTER the severity=page → pager route
        without continue=true on the pager route never matches the
        canary — the first-match-wins traversal stops at the pager
        route. The simulator must reflect that, otherwise it would
        green-light a config that pages on-call."""
        config = {
            "route": {
                "receiver": "default",
                "routes": [
                    {
                        "match": {"severity": "page"},
                        "receiver": "oncall-pager",
                    },
                    {
                        "matchers": ['action=~"canary\\..*"'],
                        "receiver": "drill-channel",
                    },
                ],
            }
        }
        receivers = resolve_receivers(config, PAGE_CANARY_ALERT_LABELS)
        self.assertEqual(receivers, ["oncall-pager"])

    def test_continue_true_on_pager_route_still_fails_check(self):
        """If the severity=page → pager route has continue=true and a
        later canary carve-out also matches, BOTH receivers are
        returned. Alertmanager would page on-call regardless of the
        drill receiver also firing — the check must treat this as a
        regression, not a pass."""
        config = {
            "route": {
                "receiver": "default",
                "routes": [
                    {
                        "match": {"severity": "page"},
                        "receiver": "oncall-pager",
                        "continue": True,
                    },
                    {
                        "matchers": ['action=~"canary\\..*"'],
                        "receiver": "drill-channel",
                    },
                ],
            }
        }
        receivers = resolve_receivers(config, PAGE_CANARY_ALERT_LABELS)
        self.assertIn("oncall-pager", receivers)
        self.assertIn("drill-channel", receivers)
        ok, dispatches, detail = check_page_canary_routing(config, "drill-channel")
        self.assertFalse(ok)
        self.assertIn("oncall-pager", detail)
        # Both matched paths must be surfaced in the detail string so
        # the worker log line (which logs detail verbatim) is enough
        # to locate BOTH offending routes — fixing only the carve-out
        # would still leave the continue=true pager route paging.
        rendered = [d.render_path() for d in dispatches]
        self.assertTrue(
            any(
                "routes[0]" in p and "receiver=oncall-pager" in p
                for p in rendered
            ),
            rendered,
        )
        self.assertTrue(
            any(
                "routes[1]" in p and "receiver=drill-channel" in p
                for p in rendered
            ),
            rendered,
        )
        for p in rendered:
            self.assertIn(p, detail)

    def test_nested_routes_inherit_receiver(self):
        """A child route without its own receiver inherits the parent's
        — matches Alertmanager semantics; the simulator must match too."""
        config = {
            "route": {
                "receiver": "default",
                "routes": [
                    {
                        "match": {"service": "jump-backend"},
                        "receiver": "jump-team",
                        "routes": [
                            {
                                "matchers": ['action=~"canary\\..*"'],
                                "receiver": "drill-channel",
                            },
                            {
                                # No receiver — inherits "jump-team".
                                "match": {"severity": "page"},
                            },
                        ],
                    },
                ],
            }
        }
        self.assertEqual(
            resolve_receivers(config, PAGE_CANARY_ALERT_LABELS),
            ["drill-channel"],
        )
        pager_labels = dict(PAGE_CANARY_ALERT_LABELS, action="real.failure")
        self.assertEqual(
            resolve_receivers(config, pager_labels),
            ["jump-team"],
        )

    def test_matcher_string_operators(self):
        """Every matcher operator the simulator advertises must work.
        A bug here (e.g. !~ treated as !=) would silently misroute the
        canary in either direction."""
        labels = {"action": "canary.page", "severity": "page"}
        cases = [
            ('action="canary.page"', True),
            ('action="canary.warning"', False),
            ('action!="canary.warning"', True),
            ('action=~"canary\\..*"', True),
            ('action=~"drill\\..*"', False),
            ('action!~"canary\\..*"', False),
            ('action!~"drill\\..*"', True),
        ]
        for raw, expected in cases:
            with self.subTest(matcher=raw):
                config = {
                    "route": {
                        "receiver": "default",
                        "routes": [
                            {"matchers": [raw], "receiver": "drill-channel"},
                        ],
                    }
                }
                receivers = resolve_receivers(config, labels)
                if expected:
                    self.assertEqual(receivers, ["drill-channel"])
                else:
                    self.assertEqual(receivers, ["default"])

    def test_regex_matchers_are_fully_anchored(self):
        """Alertmanager regex matchers anchor the whole label value.
        A partial-match implementation would let action="canary.page.x"
        slip through a "drop canary.*" deny rule — the simulator must
        not have that bug."""
        config = {
            "route": {
                "receiver": "default",
                "routes": [
                    {
                        "matchers": ['action=~"canary"'],
                        "receiver": "drill-channel",
                    },
                ],
            }
        }
        # action="canary.page" must NOT match the bare "canary" regex
        # because matching is anchored.
        self.assertEqual(
            resolve_receivers(config, {"action": "canary.page"}),
            ["default"],
        )
        self.assertEqual(
            resolve_receivers(config, {"action": "canary"}),
            ["drill-channel"],
        )


class CheckPageCanaryRoutingHelperTests(SimpleTestCase):
    def test_ok_when_only_drill_receiver_matches(self):
        ok, dispatches, detail = check_page_canary_routing(
            _config_with_carve_out(), "drill-channel"
        )
        self.assertTrue(ok)
        self.assertEqual([d.receiver for d in dispatches], ["drill-channel"])
        self.assertEqual(detail, "")

    def test_fails_when_pager_would_receive_canary(self):
        ok, dispatches, detail = check_page_canary_routing(
            _config_without_carve_out(), "drill-channel"
        )
        self.assertFalse(ok)
        self.assertEqual([d.receiver for d in dispatches], ["oncall-pager"])
        # Detail must name the canary action label and the carve-out
        # the on-call reader needs to grep for — generic to both
        # canaries, since the 04:17 deadline is owned by the task-
        # level message, not by the routing helper.
        self.assertIn("canary.page", detail)
        self.assertIn("carve-out", detail)
        # The detail must surface the matched-route path so on-call
        # can jump straight to the offending route in the staging
        # Alertmanager config without re-bisecting it by hand.
        self.assertEqual(len(dispatches), 1)
        rendered = dispatches[0].render_path()
        self.assertIn("routes[0]", rendered)
        self.assertIn("receiver=oncall-pager", rendered)
        self.assertIn(rendered, detail)

    def test_fails_when_drill_receiver_name_changed(self):
        # Same config, but the drill receiver was renamed and the env
        # var was not updated — still a regression, still must fail.
        ok, _, detail = check_page_canary_routing(
            _config_with_carve_out(), "drill-channel-v2"
        )
        self.assertFalse(ok)
        self.assertIn("drill-channel", detail)


class MatchedRoutePathTests(SimpleTestCase):
    """The matched-route path output is what lets on-call jump
    straight to the offending route in the staging Alertmanager
    config without re-running the UI's "test matching tree" tool.
    These tests pin the path shape for each of the regressions the
    receiver-level tests above already cover."""

    def test_dropped_carve_out_path_points_to_pager_route(self):
        dispatches = resolve_dispatch(
            _config_without_carve_out(), PAGE_CANARY_ALERT_LABELS
        )
        self.assertEqual(len(dispatches), 1)
        path = dispatches[0].render_path()
        # Root step, then the only child (index 0) carrying the
        # severity="page" matcher, ending at the pager receiver.
        self.assertEqual(
            path,
            'route → routes[0] (severity="page") → receiver=oncall-pager',
        )

    def test_reordered_carve_out_path_points_to_pager_route(self):
        """A carve-out placed AFTER the pager route never matches; the
        rendered path must point at the pager route (routes[0]), not
        at the still-present but unreachable drill carve-out."""
        config = {
            "route": {
                "receiver": "default",
                "routes": [
                    {
                        "match": {"severity": "page"},
                        "receiver": "oncall-pager",
                    },
                    {
                        "matchers": ['action=~"canary\\..*"'],
                        "receiver": "drill-channel",
                    },
                ],
            }
        }
        dispatches = resolve_dispatch(config, PAGE_CANARY_ALERT_LABELS)
        self.assertEqual(len(dispatches), 1)
        path = dispatches[0].render_path()
        self.assertEqual(
            path,
            'route → routes[0] (severity="page") → receiver=oncall-pager',
        )

    def test_continue_true_returns_both_paths_in_dispatch_order(self):
        """A continue=true pager route followed by a matching canary
        carve-out yields two dispatches; both paths must be returned
        in dispatch order so on-call sees BOTH routes that need
        editing, not just the first."""
        config = {
            "route": {
                "receiver": "default",
                "routes": [
                    {
                        "match": {"severity": "page"},
                        "receiver": "oncall-pager",
                        "continue": True,
                    },
                    {
                        "matchers": ['action=~"canary\\..*"'],
                        "receiver": "drill-channel",
                    },
                ],
            }
        }
        dispatches = resolve_dispatch(config, PAGE_CANARY_ALERT_LABELS)
        self.assertEqual(
            [d.render_path() for d in dispatches],
            [
                'route → routes[0] (severity="page") → receiver=oncall-pager',
                'route → routes[1] (action=~"canary\\..*") → receiver=drill-channel',
            ],
        )

    def test_path_includes_nested_route_indices(self):
        """When the matching route lives under a parent route, the
        rendered path must include every intermediate node so on-call
        can navigate the nested structure — not just the leaf."""
        config = {
            "route": {
                "receiver": "default",
                "routes": [
                    {
                        "match": {"service": "jump-backend"},
                        "receiver": "jump-team",
                        "routes": [
                            {
                                "matchers": ['action=~"canary\\..*"'],
                                "receiver": "drill-channel",
                            },
                        ],
                    },
                ],
            }
        }
        dispatches = resolve_dispatch(config, PAGE_CANARY_ALERT_LABELS)
        self.assertEqual(len(dispatches), 1)
        self.assertEqual(
            dispatches[0].render_path(),
            (
                'route → routes[0] (service="jump-backend") → '
                'routes[0] (action=~"canary\\..*") → receiver=drill-channel'
            ),
        )

    def test_dispatch_carries_typed_path_not_just_string(self):
        """``Dispatch.path`` must be a structured tuple of
        ``MatchedRouteStep``s, not just a pre-rendered string —
        callers that want to render the path differently (or log
        individual indices) need access to the underlying data."""
        dispatches = resolve_dispatch(
            _config_without_carve_out(), PAGE_CANARY_ALERT_LABELS
        )
        d = dispatches[0]
        self.assertIsInstance(d, Dispatch)
        self.assertEqual(d.path[0].index, None)
        self.assertEqual(d.path[0].receiver, "default")
        self.assertEqual(d.path[1].index, 0)
        self.assertEqual(d.path[1].matchers, ('severity="page"',))
        self.assertEqual(d.path[1].receiver, "oncall-pager")


class MatchedRouteLineNumbersTests(SimpleTestCase):
    """When the config is loaded via ``load_config_with_lines``, the
    rendered matched-route path must carry an ``@ L<n>`` source-line
    annotation on each route node — counting routes by hand from the
    top of the staging Alertmanager config is fine for a 50-line
    file, painful once nested routes and ``continue: true`` blocks
    pile up. The line number lets on-call jump straight to the
    offending line in their editor."""

    _DROPPED_CARVE_OUT_YAML = (
        "route:\n"              # L1
        "  receiver: default\n" # L2  ← root mapping starts here
        "  routes:\n"           # L3
        "    - match:\n"        # L4  ← routes[0] mapping starts here
        "        severity: page\n"  # L5
        "      receiver: oncall-pager\n"  # L6
    )

    def test_render_path_includes_source_line_numbers(self):
        config = alertmanager_routing.load_config_with_lines(
            self._DROPPED_CARVE_OUT_YAML
        )
        dispatches = resolve_dispatch(config, PAGE_CANARY_ALERT_LABELS)
        self.assertEqual(len(dispatches), 1)
        # Root mapping's first key is on L2; the matched child route's
        # first key (``match:``) is on L4. Format must place the line
        # number right after the route token and before any matcher
        # parens — see the task spec example:
        # ``routes[0] @ L42 (severity="page") → receiver=oncall-pager``.
        self.assertEqual(
            dispatches[0].render_path(),
            'route @ L2 → routes[0] @ L4 (severity="page") '
            "→ receiver=oncall-pager",
        )

    def test_step_carries_typed_line_number(self):
        """Callers that want to render the path differently (or log
        individual line numbers) need access to the underlying data,
        not just the pre-rendered string."""
        config = alertmanager_routing.load_config_with_lines(
            self._DROPPED_CARVE_OUT_YAML
        )
        steps = resolve_dispatch(config, PAGE_CANARY_ALERT_LABELS)[0].path
        self.assertEqual(steps[0].line, 2)
        self.assertEqual(steps[1].line, 4)

    def test_line_numbers_absent_when_loaded_without_line_info(self):
        """Plain-dict input (programmatic callers, older tests) has
        no line info available. The renderer must drop the ``@ L<n>``
        annotation in that case rather than emit a misleading
        synthetic line number — and rather than crash on every
        existing call site that builds configs in Python."""
        dispatches = resolve_dispatch(
            _config_without_carve_out(), PAGE_CANARY_ALERT_LABELS
        )
        path = dispatches[0].render_path()
        self.assertNotIn("@ L", path)
        # And the legacy index-only format is preserved verbatim so
        # the existing MatchedRoutePathTests assertions stay valid.
        self.assertEqual(
            path,
            'route → routes[0] (severity="page") → receiver=oncall-pager',
        )
        for step in dispatches[0].path:
            self.assertIsNone(step.line)

    def test_nested_route_line_numbers(self):
        """Each intermediate route on a nested path must carry its
        own line number so on-call can navigate the nested structure
        — not just the leaf."""
        raw = (
            "route:\n"                          # L1
            "  receiver: default\n"             # L2
            "  routes:\n"                       # L3
            "    - match:\n"                    # L4
            "        service: jump-backend\n"   # L5
            "      receiver: jump-team\n"       # L6
            "      routes:\n"                   # L7
            "        - matchers:\n"             # L8
            "            - 'action=~\"canary\\..*\"'\n"  # L9
            "          receiver: drill-channel\n"        # L10
        )
        config = alertmanager_routing.load_config_with_lines(raw)
        dispatches = resolve_dispatch(config, PAGE_CANARY_ALERT_LABELS)
        self.assertEqual(len(dispatches), 1)
        lines = [s.line for s in dispatches[0].path]
        # root → outer match-on-service route → inner canary carve-out.
        self.assertEqual(lines, [2, 4, 8])
        rendered = dispatches[0].render_path()
        self.assertIn("route @ L2", rendered)
        self.assertIn("routes[0] @ L4", rendered)
        self.assertIn("routes[0] @ L8", rendered)

    def test_loader_does_not_leak_line_into_matcher_traversal(self):
        """``__line__`` must be attached as an attribute, NOT a dict
        key — otherwise inner mappings like ``match:`` would carry a
        spurious ``__line__`` key that ``_matchers_for_route`` would
        turn into a synthetic ``__line__="N"`` matcher, silently
        weakening the whole routing assertion."""
        config = alertmanager_routing.load_config_with_lines(
            self._DROPPED_CARVE_OUT_YAML
        )
        # The inner match dict must not have leaked the line as a key.
        match_dict = config["route"]["routes"][0]["match"]
        self.assertNotIn("__line__", match_dict)
        # And resolution must still produce exactly the same receiver
        # set as the plain-dict equivalent — proof that no synthetic
        # matcher snuck in.
        self.assertEqual(
            resolve_receivers(config, PAGE_CANARY_ALERT_LABELS),
            resolve_receivers(
                _config_without_carve_out(), PAGE_CANARY_ALERT_LABELS
            ),
        )


class MalformedConfigErrorLocationTests(SimpleTestCase):
    """When the simulator rejects a config it must point at the
    offending route by index + source line, the same way successful
    dispatches do — otherwise on-call gets the old "count routes
    from the top" problem in the malformed-config path that the
    line-number annotation was meant to solve everywhere else."""

    def test_non_root_route_missing_receiver_includes_index_and_line(self):
        """The "non-root route has no receiver" branch is the one the
        task spec calls out. It is defensive — ``resolve_dispatch``
        always supplies a non-None ``inherited_receiver`` to the
        first level of children — so we exercise ``_dispatch``
        directly with ``inherited_receiver=None`` to model the
        scenario the guard exists to catch (e.g. a future refactor
        that loses receiver inheritance somewhere mid-tree). The
        ValueError must name the offending route by index in its
        parent's ``routes`` list AND by source line so on-call can
        open the staging Alertmanager config straight at the right
        place."""
        raw = (
            "route:\n"                          # L1
            "  receiver: default\n"             # L2
            "  routes:\n"                       # L3
            "    - matchers:\n"                 # L4  ← routes[0]: has its own receiver
            "        - 'action=~\"drill\\..*\"'\n"  # L5
            "      receiver: drill-channel\n"   # L6
            "    - match:\n"                    # L7  ← routes[1]: NO receiver — the offender
            "        severity: page\n"          # L8
        )
        config = alertmanager_routing.load_config_with_lines(raw)
        offender = config["route"]["routes"][1]
        # Drive _dispatch directly on the offending route with
        # ``inherited_receiver=None`` and the same ``route_index``
        # it would carry when reached via its parent's iteration.
        # That's the exact state the defensive guard exists for:
        # a future refactor that lets a receiver-less route be
        # dispatched without inheriting one from above.
        with self.assertRaises(ValueError) as ctx:
            alertmanager_routing._dispatch(
                offender,
                {"severity": "page"},
                inherited_receiver=None,
                prefix=(),
                route_index=1,
            )
        msg = str(ctx.exception)
        self.assertIn("routes[1]", msg)
        self.assertIn("@ L7", msg)
        self.assertIn("no receiver", msg)

    def test_non_root_missing_receiver_without_line_info_still_carries_index(self):
        """Plain-dict configs (programmatic callers, older tests)
        have no line info; the index annotation must still appear,
        and the ``@ L<n>`` suffix must be dropped rather than
        emitted with a misleading synthetic value."""
        offender = {"match": {"severity": "page"}}  # no receiver
        with self.assertRaises(ValueError) as ctx:
            alertmanager_routing._dispatch(
                offender,
                {"severity": "page"},
                inherited_receiver=None,
                prefix=(),
                route_index=2,
            )
        msg = str(ctx.exception)
        self.assertIn("routes[2]", msg)
        self.assertNotIn("@ L", msg)
        self.assertIn("no receiver", msg)

    def test_unparseable_matcher_includes_route_location(self):
        """A matcher string the simulator can't parse must surface
        the offending route's location, not just the raw matcher
        text — the matcher alone doesn't tell on-call which route
        in the file to edit."""
        raw = (
            "route:\n"                          # L1
            "  receiver: default\n"             # L2
            "  routes:\n"                       # L3
            "    - matchers:\n"                 # L4  ← routes[0]
            "        - 'this is not a matcher'\n"  # L5
            "      receiver: drill-channel\n"   # L6
        )
        config = alertmanager_routing.load_config_with_lines(raw)
        with self.assertRaises(ValueError) as ctx:
            resolve_dispatch(config, PAGE_CANARY_ALERT_LABELS)
        msg = str(ctx.exception)
        self.assertIn("routes[0]", msg)
        self.assertIn("@ L4", msg)
        self.assertIn("unparseable matcher", msg)

    def test_root_missing_receiver_includes_source_line(self):
        """The top-level no-receiver branch must also carry the root
        mapping's source line — same reason: don't make on-call
        eyeball the top of the file to find the missing key."""
        raw = (
            "route:\n"            # L1
            "  group_by: []\n"    # L2  ← root mapping starts here (no receiver key anywhere)
            "  routes: []\n"      # L3
        )
        config = alertmanager_routing.load_config_with_lines(raw)
        with self.assertRaises(ValueError) as ctx:
            resolve_dispatch(config, PAGE_CANARY_ALERT_LABELS)
        msg = str(ctx.exception)
        self.assertIn("root route", msg)
        self.assertIn("@ L2", msg)
        self.assertIn("no receiver", msg)


class UnknownReceiverNameTests(SimpleTestCase):
    """A route that resolves to a receiver name not declared in the
    config's top-level ``receivers:`` list (e.g. a typo like
    ``drill-chanel``) must be rejected by the simulator with the
    offending route's location AND the bad receiver name in the
    message — otherwise on-call has to grep ``receivers:`` by hand
    after seeing only the much-later "wrong receiver" canary failure."""

    def test_unknown_child_receiver_includes_location_and_name(self):
        raw = (
            "route:\n"                                  # L1
            "  receiver: default\n"                     # L2
            "  routes:\n"                               # L3
            "    - matchers:\n"                         # L4  ← routes[0]: typo'd receiver
            "        - 'action=~\"canary\\..*\"'\n"     # L5
            "      receiver: drill-chanel\n"            # L6  ← missing 'n'
            "    - match:\n"                            # L7
            "        severity: page\n"                  # L8
            "      receiver: oncall-pager\n"            # L9
            "receivers:\n"                              # L10
            "  - name: default\n"                       # L11
            "  - name: drill-channel\n"                 # L12
            "  - name: oncall-pager\n"                  # L13
        )
        config = alertmanager_routing.load_config_with_lines(raw)
        with self.assertRaises(ValueError) as ctx:
            resolve_dispatch(config, PAGE_CANARY_ALERT_LABELS)
        msg = str(ctx.exception)
        self.assertIn("routes[0]", msg)
        self.assertIn("@ L4", msg)
        self.assertIn("'drill-chanel'", msg)
        self.assertIn("receivers", msg)

    def test_unknown_root_receiver_includes_location_and_name(self):
        raw = (
            "route:\n"                          # L1
            "  receiver: defualt\n"             # L2  ← typo'd root receiver
            "  routes: []\n"                    # L3
            "receivers:\n"                      # L4
            "  - name: default\n"               # L5
        )
        config = alertmanager_routing.load_config_with_lines(raw)
        with self.assertRaises(ValueError) as ctx:
            resolve_dispatch(config, PAGE_CANARY_ALERT_LABELS)
        msg = str(ctx.exception)
        self.assertIn("root route", msg)
        self.assertIn("@ L2", msg)
        self.assertIn("'defualt'", msg)
        self.assertIn("receivers", msg)

    def test_known_receiver_with_receivers_list_present_passes(self):
        """Sanity check: when the receivers list is present AND the
        resolved name matches, the simulator must not raise — i.e.
        the cross-check accepts the happy path, not just rejects."""
        raw = (
            "route:\n"
            "  receiver: default\n"
            "  routes:\n"
            "    - matchers:\n"
            "        - 'action=~\"canary\\..*\"'\n"
            "      receiver: drill-channel\n"
            "receivers:\n"
            "  - name: default\n"
            "  - name: drill-channel\n"
        )
        config = alertmanager_routing.load_config_with_lines(raw)
        dispatches = resolve_dispatch(config, PAGE_CANARY_ALERT_LABELS)
        self.assertEqual([d.receiver for d in dispatches], ["drill-channel"])


class UnknownReceiverPostsLocationTests(SimpleTestCase):
    """The ``except ValueError`` branch in
    ``check_audit_page_canary_routing`` must surface the unknown-
    receiver location + name verbatim in the drill-channel message,
    just like the other malformed-config branches."""

    @override_settings(
        STAGING_ALERTMANAGER_URL="https://am.staging.example.com",
        STAGING_DRILL_RECEIVER="drill-channel",
        STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
        CACHES=_LOCMEM_CACHE,
    )
    def test_drill_channel_message_includes_unknown_receiver_name(self):
        raw = (
            "route:\n"                                  # L1
            "  receiver: default\n"                     # L2
            "  routes:\n"                               # L3
            "    - matchers:\n"                         # L4  ← routes[0]
            "        - 'action=~\"canary\\..*\"'\n"     # L5
            "      receiver: drill-chanel\n"            # L6  ← typo
            "receivers:\n"                              # L7
            "  - name: default\n"                       # L8
            "  - name: drill-channel\n"                 # L9
        )
        with patch.object(
            tasks, "_fetch_alertmanager_config_yaml", return_value=raw
        ), patch.object(tasks, "_post_drill_channel") as post:
            result = tasks.check_audit_page_canary_routing()
        self.assertEqual(result, "failed:simulator")
        post.assert_called_once()
        message = post.call_args.args[1]
        self.assertIn("rejected by routing simulator", message)
        self.assertIn("routes[0]", message)
        self.assertIn("@ L4", message)
        self.assertIn("'drill-chanel'", message)
        self.assertNotIn("ValueError(", message)


class RoutingSimulatorRejectionPostsLocationTests(SimpleTestCase):
    """The ``except ValueError`` branch in
    ``check_audit_page_canary_routing`` must surface the location
    annotation verbatim in the drill-channel message — that's the
    whole point of putting it in the ValueError in the first place."""

    @override_settings(
        STAGING_ALERTMANAGER_URL="https://am.staging.example.com",
        STAGING_DRILL_RECEIVER="drill-channel",
        STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
        CACHES=_LOCMEM_CACHE,
    )
    def test_drill_channel_message_includes_route_location(self):
        # Use an unparseable matcher to trip the simulator — that
        # branch is reachable from ``resolve_dispatch`` (the
        # no-inherited-receiver branch is defensive and only fires
        # when ``_dispatch`` is called directly, so it's covered by
        # a unit test against ``_dispatch`` itself).
        raw = (
            "route:\n"                                  # L1
            "  receiver: default\n"                     # L2
            "  routes:\n"                               # L3
            "    - matchers:\n"                         # L4  ← routes[0]
            "        - 'this is not a matcher'\n"       # L5
            "      receiver: drill-channel\n"           # L6
        )
        with patch.object(
            tasks, "_fetch_alertmanager_config_yaml", return_value=raw
        ), patch.object(tasks, "_post_drill_channel") as post:
            result = tasks.check_audit_page_canary_routing()
        self.assertEqual(result, "failed:simulator")
        post.assert_called_once()
        message = post.call_args.args[1]
        self.assertIn("rejected by routing simulator", message)
        self.assertIn("routes[", message)
        self.assertIn("@ L", message)
        # And the bare ``ValueError(...)`` repr wrapper must NOT be
        # in the message — we switched from ``{exc!r}`` to ``{exc}``
        # specifically so the location reads cleanly.
        self.assertNotIn("ValueError(", message)


class CheckAuditPageCanaryRoutingTaskTests(SimpleTestCase):
    """End-to-end behaviour of the scheduled task: misconfig fails
    closed, fetch errors fail closed, a bad config posts to the drill
    channel, and a good config returns ok without posting."""

    @staticmethod
    def _config_yaml(config_dict):
        return yaml.safe_dump(config_dict)

    @override_settings(
        STAGING_ALERTMANAGER_URL="https://am.staging.example.com",
        STAGING_DRILL_RECEIVER=None,
        STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
        CACHES=_LOCMEM_CACHE,
    )
    def test_missing_drill_receiver_setting_fails_closed(self):
        with patch.object(tasks, "_post_drill_channel") as post:
            result = tasks.check_audit_page_canary_routing()
        self.assertEqual(result, "failed:misconfigured")
        post.assert_called_once()
        # _post_drill_channel signature is (spec, message); message is args[1].
        self.assertIs(post.call_args.args[0], tasks._PAGE_CANARY)
        self.assertIn("STAGING_DRILL_RECEIVER", post.call_args.args[1])

    @override_settings(
        STAGING_ALERTMANAGER_URL=None,
        STAGING_DRILL_RECEIVER="drill-channel",
        STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
        CACHES=_LOCMEM_CACHE,
    )
    def test_missing_alertmanager_url_fails_closed(self):
        with patch.object(tasks, "_post_drill_channel") as post:
            result = tasks.check_audit_page_canary_routing()
        self.assertEqual(result, "failed:fetch")
        post.assert_called_once()
        self.assertIs(post.call_args.args[0], tasks._PAGE_CANARY)

    @override_settings(
        STAGING_ALERTMANAGER_URL="https://am.staging.example.com",
        STAGING_DRILL_RECEIVER="drill-channel",
        STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
        CACHES=_LOCMEM_CACHE,
    )
    def test_good_config_returns_ok_and_does_not_post(self):
        raw = self._config_yaml(_config_with_carve_out())
        with patch.object(
            tasks, "_fetch_alertmanager_config_yaml", return_value=raw
        ), patch.object(tasks, "_post_drill_channel") as post:
            result = tasks.check_audit_page_canary_routing()
        self.assertEqual(result, "ok")
        post.assert_not_called()

    @override_settings(
        STAGING_ALERTMANAGER_URL="https://am.staging.example.com",
        STAGING_DRILL_RECEIVER="drill-channel",
        STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
        CACHES=_LOCMEM_CACHE,
    )
    def test_dropped_carve_out_reports_to_drill_channel(self):
        raw = self._config_yaml(_config_without_carve_out())
        with patch.object(
            tasks, "_fetch_alertmanager_config_yaml", return_value=raw
        ), patch.object(tasks, "_post_drill_channel") as post:
            result = tasks.check_audit_page_canary_routing()
        self.assertEqual(result, "failed:wrong_receiver")
        post.assert_called_once()
        message = post.call_args.args[1]
        self.assertIn("oncall-pager", message)
        self.assertIn("04:17", message)
        # The drill-channel message must include the matched-route
        # path so on-call can open the offending route in the staging
        # Alertmanager config without re-running the UI's "test
        # matching tree" bisector. The path must carry an ``@ L<n>``
        # source-line annotation on each route node — counting routes
        # from the top of the file is painful once nested routes pile
        # up; the line number lets on-call jump straight to the
        # offending line in their editor.
        self.assertIn("Matched route(s):", message)
        self.assertIn('(severity="page")', message)
        self.assertIn("receiver=oncall-pager", message)
        self.assertRegex(message, r"routes\[0\] @ L\d+")
        self.assertRegex(message, r"route @ L\d+")

    @override_settings(
        STAGING_ALERTMANAGER_URL="https://am.staging.example.com",
        STAGING_DRILL_RECEIVER="drill-channel",
        STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
        CACHES=_LOCMEM_CACHE,
    )
    def test_invalid_yaml_fails_closed(self):
        with patch.object(
            tasks,
            "_fetch_alertmanager_config_yaml",
            return_value="route: [unterminated",
        ), patch.object(tasks, "_post_drill_channel") as post:
            result = tasks.check_audit_page_canary_routing()
        self.assertEqual(result, "failed:parse")
        post.assert_called_once()


class PageCanaryLabelsParityTests(SimpleTestCase):
    """The labels the routing check verifies MUST match the labels the
    page canary actually emits. If the canary's _PAGE_CANARY spec drifts
    away from PAGE_CANARY_ALERT_LABELS, the check would happily green-
    light a config that pages on-call for the real canary run — the
    exact failure mode this whole subsystem exists to prevent."""

    def test_action_entity_severity_match_page_canary_spec(self):
        spec = tasks._PAGE_CANARY
        self.assertEqual(PAGE_CANARY_ALERT_LABELS["action"], spec.action)
        self.assertEqual(PAGE_CANARY_ALERT_LABELS["entity_type"], spec.entity_type)
        self.assertEqual(PAGE_CANARY_ALERT_LABELS["severity"], spec.severity)
        self.assertEqual(PAGE_CANARY_ALERT_LABELS["alertname"], spec.alert_name)

    def test_labels_match_audit_alerts_rule_file(self):
        """alertname + severity + service + component must match the
        AuditRecordFailuresPage rule in ops/prometheus/audit_alerts.yml.
        A drift here would make the routing check assert against labels
        Alertmanager never sees."""
        rule_file = (
            Path(alertmanager_routing.__file__).resolve().parents[2]
            / "ops" / "prometheus" / "audit_alerts.yml"
        )
        rules_doc = yaml.safe_load(rule_file.read_text())
        page_rule = next(
            r for g in rules_doc["groups"] for r in g["rules"]
            if r["alert"] == "AuditRecordFailuresPage"
        )
        rule_labels = page_rule["labels"]
        self.assertEqual(PAGE_CANARY_ALERT_LABELS["severity"], rule_labels["severity"])
        self.assertEqual(PAGE_CANARY_ALERT_LABELS["service"], rule_labels["service"])
        self.assertEqual(
            PAGE_CANARY_ALERT_LABELS["component"], rule_labels["component"]
        )


class WarningCanaryLabelsParityTests(SimpleTestCase):
    """Mirror of the page-canary parity check for the warning canary.

    Same regression class: if _WARNING_CANARY drifts away from
    WARNING_CANARY_ALERT_LABELS, the routing assertion would happily
    green-light a config that misroutes the real warning-canary run.
    """

    def test_action_entity_severity_match_warning_canary_spec(self):
        spec = tasks._WARNING_CANARY
        self.assertEqual(WARNING_CANARY_ALERT_LABELS["action"], spec.action)
        self.assertEqual(
            WARNING_CANARY_ALERT_LABELS["entity_type"], spec.entity_type
        )
        self.assertEqual(WARNING_CANARY_ALERT_LABELS["severity"], spec.severity)
        self.assertEqual(WARNING_CANARY_ALERT_LABELS["alertname"], spec.alert_name)

    def test_labels_match_audit_alerts_rule_file(self):
        rule_file = (
            Path(alertmanager_routing.__file__).resolve().parents[2]
            / "ops" / "prometheus" / "audit_alerts.yml"
        )
        rules_doc = yaml.safe_load(rule_file.read_text())
        warning_rule = next(
            r for g in rules_doc["groups"] for r in g["rules"]
            if r["alert"] == "AuditRecordFailuresWarning"
        )
        rule_labels = warning_rule["labels"]
        self.assertEqual(
            WARNING_CANARY_ALERT_LABELS["severity"], rule_labels["severity"]
        )
        self.assertEqual(
            WARNING_CANARY_ALERT_LABELS["service"], rule_labels["service"]
        )
        self.assertEqual(
            WARNING_CANARY_ALERT_LABELS["component"], rule_labels["component"]
        )


class InhibitRuleDetectionTests(SimpleTestCase):
    """An inhibit rule whose target matches a canary's labels would
    silence the canary the moment any source alert fires. The appear-
    phase poll would then see no active alert and report "did not
    appear" — pointing ops at the rule or pipeline rather than at the
    routing config. The simulator must catch that drift for both
    canaries."""

    @staticmethod
    def _config_with_inhibit(target_matchers):
        return {
            "route": {
                "receiver": "default",
                "routes": [
                    {
                        "matchers": ['action=~"canary\\..*"'],
                        "receiver": "drill-channel",
                    },
                ],
            },
            "inhibit_rules": [
                {
                    "source_matchers": ['alertname="Maintenance"'],
                    "target_matchers": target_matchers,
                }
            ],
        }

    def test_inhibit_targeting_page_canary_is_detected(self):
        config = self._config_with_inhibit(['severity="page"'])
        rules = find_inhibiting_rules(config, PAGE_CANARY_ALERT_LABELS)
        self.assertEqual(len(rules), 1)
        ok, receivers, detail = check_canary_routing(
            config,
            labels=PAGE_CANARY_ALERT_LABELS,
            action_label="canary.page",
            expected_receiver="drill-channel",
        )
        self.assertFalse(ok)
        self.assertEqual(receivers, [])
        self.assertIn("inhibit_rules", detail)
        self.assertIn("canary.page", detail)

    def test_inhibit_targeting_warning_canary_is_detected(self):
        config = self._config_with_inhibit(
            ['service="jump-backend"', 'severity="warning"']
        )
        ok, _, detail = check_warning_canary_routing(config, "drill-channel")
        self.assertFalse(ok)
        self.assertIn("inhibit_rules", detail)
        self.assertIn("canary.warning", detail)

    def test_inhibit_not_targeting_canary_is_ignored(self):
        # Targets only a completely unrelated alert — must not flag.
        config = self._config_with_inhibit(['alertname="UnrelatedThing"'])
        self.assertEqual(
            find_inhibiting_rules(config, PAGE_CANARY_ALERT_LABELS), []
        )
        self.assertEqual(
            find_inhibiting_rules(config, WARNING_CANARY_ALERT_LABELS), []
        )

    def test_empty_target_matchers_do_not_match_everything(self):
        # An inhibit rule with no target restrictions is malformed
        # config, not a global silence; flagging every canary as
        # inhibited would drown the real signal. The simulator must
        # treat this as "does not match".
        config = {
            "route": {"receiver": "default"},
            "inhibit_rules": [{"source_matchers": ['alertname="X"']}],
        }
        self.assertEqual(
            find_inhibiting_rules(config, PAGE_CANARY_ALERT_LABELS), []
        )

    def test_legacy_target_match_form_is_supported(self):
        # Older Alertmanager configs use ``target_match`` (legacy
        # equality dict) instead of ``target_matchers``. The simulator
        # must understand both or a legacy-style silence would slip by.
        config = {
            "route": {"receiver": "default"},
            "inhibit_rules": [
                {
                    "source_match": {"alertname": "X"},
                    "target_match": {
                        "action": "canary.page",
                        "service": "jump-backend",
                    },
                }
            ],
        }
        self.assertEqual(
            len(find_inhibiting_rules(config, PAGE_CANARY_ALERT_LABELS)), 1
        )


class WarningCanaryRoutingResolutionTests(SimpleTestCase):
    """Warning-canary counterparts of the page-canary routing tests.

    The page canary tests above cover the simulator's core behaviour;
    these specifically pin that the warning canary (action=canary.warning,
    severity=warning) is handled identically — the regression this whole
    subsystem exists to catch applies to both action labels."""

    def test_carve_out_routes_warning_canary_to_drill_channel(self):
        receivers = resolve_receivers(
            _config_with_carve_out(), WARNING_CANARY_ALERT_LABELS
        )
        self.assertEqual(receivers, ["drill-channel"])

    def test_dropped_carve_out_falls_through_to_default(self):
        # Without the carve-out and with no severity=warning route, the
        # warning canary falls through to the catch-all "default"
        # receiver — still NOT the configured drill-channel, so the
        # check must fail.
        ok, dispatches, detail = check_warning_canary_routing(
            _config_without_carve_out(), "drill-channel"
        )
        self.assertFalse(ok)
        self.assertEqual([d.receiver for d in dispatches], ["default"])
        self.assertIn("canary.warning", detail)
        self.assertIn("carve-out", detail)

    def test_good_config_passes_for_warning_canary(self):
        ok, dispatches, detail = check_warning_canary_routing(
            _config_with_carve_out(), "drill-channel"
        )
        self.assertTrue(ok)
        self.assertEqual([d.receiver for d in dispatches], ["drill-channel"])
        self.assertEqual(detail, "")


class CheckAuditWarningCanaryRoutingTaskTests(SimpleTestCase):
    """End-to-end behaviour of the warning-canary routing task.

    Mirrors CheckAuditPageCanaryRoutingTaskTests but routes through the
    warning canary spec — so a regression on either canary surfaces in
    the drill channel BEFORE the next staging run misreports.
    """

    @staticmethod
    def _config_yaml(config_dict):
        return yaml.safe_dump(config_dict)

    @override_settings(
        STAGING_ALERTMANAGER_URL="https://am.staging.example.com",
        STAGING_DRILL_RECEIVER=None,
        STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
        CACHES=_LOCMEM_CACHE,
    )
    def test_missing_drill_receiver_setting_fails_closed(self):
        with patch.object(tasks, "_post_drill_channel") as post:
            result = tasks.check_audit_warning_canary_routing()
        self.assertEqual(result, "failed:misconfigured")
        post.assert_called_once()
        self.assertIs(post.call_args.args[0], tasks._WARNING_CANARY)
        self.assertIn("warning canary", post.call_args.args[1])

    @override_settings(
        STAGING_ALERTMANAGER_URL="https://am.staging.example.com",
        STAGING_DRILL_RECEIVER="drill-channel",
        STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
        CACHES=_LOCMEM_CACHE,
    )
    def test_good_config_returns_ok_and_does_not_post(self):
        raw = self._config_yaml(_config_with_carve_out())
        with patch.object(
            tasks, "_fetch_alertmanager_config_yaml", return_value=raw
        ), patch.object(tasks, "_post_drill_channel") as post:
            result = tasks.check_audit_warning_canary_routing()
        self.assertEqual(result, "ok")
        post.assert_not_called()

    @override_settings(
        STAGING_ALERTMANAGER_URL="https://am.staging.example.com",
        STAGING_DRILL_RECEIVER="drill-channel",
        STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
        CACHES=_LOCMEM_CACHE,
    )
    def test_dropped_carve_out_reports_to_drill_channel(self):
        raw = self._config_yaml(_config_without_carve_out())
        with patch.object(
            tasks, "_fetch_alertmanager_config_yaml", return_value=raw
        ), patch.object(tasks, "_post_drill_channel") as post:
            result = tasks.check_audit_warning_canary_routing()
        self.assertEqual(result, "failed:wrong_receiver")
        post.assert_called_once()
        message = post.call_args.args[1]
        # Failure must name the canary action label and the AM config
        # endpoint, not just "Alertmanager".
        self.assertIn("canary.warning", message)
        self.assertIn("/api/v2/status", message)

    @override_settings(
        STAGING_ALERTMANAGER_URL="https://am.staging.example.com",
        STAGING_DRILL_RECEIVER="drill-channel",
        STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
        CACHES=_LOCMEM_CACHE,
    )
    def test_inhibit_rule_targeting_canary_reports_inhibited(self):
        config = dict(_config_with_carve_out())
        config["inhibit_rules"] = [
            {
                "source_matchers": ['alertname="Maintenance"'],
                "target_matchers": ['action="canary.warning"'],
            }
        ]
        raw = self._config_yaml(config)
        with patch.object(
            tasks, "_fetch_alertmanager_config_yaml", return_value=raw
        ), patch.object(tasks, "_post_drill_channel") as post:
            result = tasks.check_audit_warning_canary_routing()
        self.assertEqual(result, "failed:inhibited")
        post.assert_called_once()
        message = post.call_args.args[1]
        self.assertIn("canary.warning", message)
        self.assertIn("inhibit_rules", message)


class PageCanaryInhibitDetectionTaskTests(SimpleTestCase):
    """The page-canary routing task must also flag inhibit rules that
    target the page canary — same silent-mute failure mode as the
    warning canary, just on the more critical alert."""

    @override_settings(
        STAGING_ALERTMANAGER_URL="https://am.staging.example.com",
        STAGING_DRILL_RECEIVER="drill-channel",
        STAGING_DRILL_WEBHOOK_URL="https://hooks.example.com/drill",
        CACHES=_LOCMEM_CACHE,
    )
    def test_inhibit_rule_targeting_page_canary_reports_inhibited(self):
        config = dict(_config_with_carve_out())
        config["inhibit_rules"] = [
            {
                "source_matchers": ['alertname="Maintenance"'],
                "target_matchers": ['action="canary.page"'],
            }
        ]
        raw = yaml.safe_dump(config)
        with patch.object(
            tasks, "_fetch_alertmanager_config_yaml", return_value=raw
        ), patch.object(tasks, "_post_drill_channel") as post:
            result = tasks.check_audit_page_canary_routing()
        self.assertEqual(result, "failed:inhibited")
        post.assert_called_once()
        message = post.call_args.args[1]
        self.assertIn("canary.page", message)
        self.assertIn("inhibit_rules", message)
        self.assertIn("/api/v2/status", message)

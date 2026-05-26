"""Management command to deliberately fail audit writes for fire-drill testing.

This command exists solely so on-call can exercise the
``audit_record_failures_total`` alert chain end-to-end against a real
Prometheus + Grafana stack in a non-prod environment. It must never be
run in production: it intentionally drops audit rows.

Usage::

    python manage.py force_audit_failure --count 60 --interval 5

See ``jump/backend/ops/README.md`` ("Fire drill") for the drill
procedure and expected alert timing.
"""

from __future__ import annotations

import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.common import audit


class _PoisonedRequest:
    """Stand-in request whose ``META`` access raises.

    ``audit.record()`` reads ``request.META[...]`` before the DB insert,
    so this is enough to force the ``except Exception`` branch without
    needing a real DB outage. The counter increment path is what we are
    drilling; the exact exception type does not matter.
    """

    user = None

    @property
    def META(self):  # noqa: N802 - Django attr name
        raise RuntimeError("force_audit_failure: poisoned request (drill)")


class Command(BaseCommand):
    help = (
        "Force audit.record() to fail repeatedly so on-call can exercise the "
        "AuditRecordFailures{Warning,Page} alerts and the Grafana panel. "
        "Refuses to run when DEBUG is False unless --i-know-this-is-not-prod is passed."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--count",
            type=int,
            default=60,
            help="Number of failed audit writes to emit (default: 60, ≈ above the page threshold over 5m at --interval 5).",
        )
        parser.add_argument(
            "--interval",
            type=float,
            default=5.0,
            help="Seconds to sleep between failures (default: 5.0).",
        )
        parser.add_argument(
            "--action",
            default="drill.force_failure",
            help="Value for the audit `action` label (default: drill.force_failure).",
        )
        parser.add_argument(
            "--entity-type",
            default="DrillEntity",
            help="Value for the audit `entity_type` label (default: DrillEntity).",
        )
        parser.add_argument(
            "--i-know-this-is-not-prod",
            action="store_true",
            help="Required to run when DEBUG is False. Drops audit rows; never use in production.",
        )

    def handle(self, *args, **opts):
        if not settings.DEBUG and not opts["i_know_this_is_not_prod"]:
            raise CommandError(
                "Refusing to run with DEBUG=False without --i-know-this-is-not-prod. "
                "This command drops audit rows and is only for drills in non-prod."
            )

        count = opts["count"]
        interval = opts["interval"]
        action = opts["action"]
        entity_type = opts["entity_type"]

        self.stdout.write(
            f"Forcing {count} audit failures with action={action!r}, "
            f"entity_type={entity_type!r}, interval={interval}s. "
            f"Watch audit_record_failures_total on /api/v1/metrics."
        )

        request = _PoisonedRequest()
        for i in range(1, count + 1):
            audit.record(
                request,
                action=action,
                entity_type=entity_type,
                entity_id=f"drill-{i}",
            )
            self.stdout.write(f"  [{i}/{count}] failure emitted")
            if i < count:
                time.sleep(interval)

        self.stdout.write(self.style.SUCCESS("Drill complete."))

"""Regression tests for the cross-worker audit-failure metric.

Two hazards we guard against here:

1. ``apps.common.audit.record()`` must increment
   ``audit_record_failures_total`` (with the correct labels) whenever
   the underlying ``AuditEntry.objects.create`` call raises. The whole
   point of the counter is to surface silent audit-trail drops, so a
   future refactor that swallows the error AND skips the ``.inc()``
   would defeat the alert and ops would never see the incident.

2. ``MetricsView``, when ``PROMETHEUS_MULTIPROC_DIR`` is set, must
   scrape via ``MultiProcessCollector`` and surface the *sum* of every
   worker's shard file rather than one worker's view. A regression
   here (e.g. dropping the multiproc branch, or always using
   ``REGISTRY``) would silently underreport failures by roughly the
   gunicorn worker count.
"""

import os
import tempfile
from unittest.mock import patch

from django.db import transaction
from django.test import Client, TestCase
from prometheus_client import CollectorRegistry, multiprocess
from prometheus_client.values import MultiProcessValue

from apps.common import audit


def _scrape_counter_value(sample_name, **labels):
    """Return the multiprocess-aggregated value of ``sample_name`` for
    the given labels in the *current* ``PROMETHEUS_MULTIPROC_DIR``, or
    ``0.0`` if no shard file has that label combo yet.

    Built on ``MultiProcessCollector`` so the assertion matches what
    ``MetricsView`` would actually serve, not the worker-local
    ``.get()`` view of the counter (which is always 0 for a label
    combo this process hasn't touched).
    """
    registry = CollectorRegistry()
    multiprocess.MultiProcessCollector(registry)
    for metric in registry.collect():
        for sample in metric.samples:
            if sample.name == sample_name and all(
                sample.labels.get(k) == v for k, v in labels.items()
            ):
                return sample.value
    return 0.0


def _write_worker_shard(tmpdir, pid, action, entity_type, amount):
    """Simulate one gunicorn worker writing ``amount`` increments to
    its own ``counter_<pid>.db`` shard file under ``tmpdir``.

    Each call uses a fresh ``MultiProcessValue`` factory so its
    ``files``/``values`` closure dict is independent — exactly the
    isolation a real forked worker has.
    """
    with patch.dict(os.environ, {"PROMETHEUS_MULTIPROC_DIR": tmpdir}):
        mmaped_value_cls = MultiProcessValue(process_identifier=lambda: pid)
        v = mmaped_value_cls(
            "counter",
            # Counter strips the trailing ``_total`` for its internal
            # metric name; the sample name keeps the suffix. The mmap
            # key encodes both, so we pass them the same way Counter
            # does in prometheus_client.
            "audit_record_failures",
            "audit_record_failures_total",
            ("action", "entity_type"),
            (action, entity_type),
            "Number of audit-trail writes that raised.",
        )
        v.inc(amount)


class RecordIncrementsCounterOnFailureTest(TestCase):
    """``audit.record()`` swallows the DB error AND moves the metric."""

    def test_create_failure_increments_counter_with_correct_labels(self):
        # Unique labels so we don't collide with other tests sharing
        # the per-process PROMETHEUS_MULTIPROC_DIR set by settings.
        action = "test.record.failure"
        entity_type = "TestEntity.failure"

        before = _scrape_counter_value(
            "audit_record_failures_total",
            action=action,
            entity_type=entity_type,
        )

        with patch(
            "apps.common.audit.AuditEntry.objects.create",
            side_effect=RuntimeError("simulated DB outage"),
        ):
            # record() is best-effort by contract — it MUST NOT re-raise.
            with transaction.atomic():
                audit.record(None, action, entity_type, 42)

        after = _scrape_counter_value(
            "audit_record_failures_total",
            action=action,
            entity_type=entity_type,
        )
        self.assertEqual(after - before, 1.0)

    def test_create_success_does_not_increment_counter(self):
        # The counter is a failure signal; the happy path must not
        # touch it, otherwise alerts fire on healthy traffic.
        action = "test.record.success"
        entity_type = "TestEntity.success"

        before = _scrape_counter_value(
            "audit_record_failures_total",
            action=action,
            entity_type=entity_type,
        )
        with patch(
            "apps.common.audit.AuditEntry.objects.create",
            return_value=None,
        ):
            with transaction.atomic():
                audit.record(None, action, entity_type, 7)
        after = _scrape_counter_value(
            "audit_record_failures_total",
            action=action,
            entity_type=entity_type,
        )
        self.assertEqual(after - before, 0.0)


class MetricsViewMultiprocessAggregationTest(TestCase):
    """``MetricsView`` sums shard files from all simulated workers."""

    def test_metrics_endpoint_sums_two_worker_shards(self):
        action = "note.create"
        entity_type = "ClinicalNote"

        with tempfile.TemporaryDirectory() as tmpdir:
            # Two simulated workers, each with its own shard file.
            _write_worker_shard(tmpdir, 90001, action, entity_type, 3)
            _write_worker_shard(tmpdir, 90002, action, entity_type, 5)

            # MetricsView re-reads PROMETHEUS_MULTIPROC_DIR at request
            # time and points MultiProcessCollector at it, so patching
            # the env here is enough to redirect the scrape.
            with patch.dict(os.environ, {"PROMETHEUS_MULTIPROC_DIR": tmpdir}):
                client = Client()
                # Loopback is unconditionally allowed; no token needed.
                resp = client.get("/api/v1/metrics", REMOTE_ADDR="127.0.0.1")

        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn(
            'audit_record_failures_total{action="note.create",'
            'entity_type="ClinicalNote"} 8.0',
            body,
        )

    def test_multiprocess_collector_sums_three_worker_shards(self):
        # Direct MultiProcessCollector assertion isolates the
        # aggregation math from the view's auth + response wrapping,
        # so a regression in either layer surfaces independently.
        action = "portal.publish"
        entity_type = "AwarenessPost"

        with tempfile.TemporaryDirectory() as tmpdir:
            _write_worker_shard(tmpdir, 91001, action, entity_type, 2)
            _write_worker_shard(tmpdir, 91002, action, entity_type, 4)
            _write_worker_shard(tmpdir, 91003, action, entity_type, 1)

            registry = CollectorRegistry()
            multiprocess.MultiProcessCollector(registry, path=tmpdir)

            total = None
            for metric in registry.collect():
                for sample in metric.samples:
                    if (
                        sample.name == "audit_record_failures_total"
                        and sample.labels.get("action") == action
                        and sample.labels.get("entity_type") == entity_type
                    ):
                        total = sample.value
            self.assertEqual(total, 7.0)

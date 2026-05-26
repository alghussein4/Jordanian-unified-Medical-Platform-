"""Lightweight in-process metrics registry.

This module provides a dependency-free counter primitive that exposes
metrics in Prometheus text exposition format. It is intentionally minimal:
we do not (yet) ship a full Prometheus/statsd client, but ops can already
scrape ``GET /api/v1/metrics`` to alert on counters such as
``audit_record_failures_total``.

Counters are process-local. With multiple gunicorn workers, each worker
exposes its own counter values; a Prometheus scrape will hit one worker at
a time, so alerting should be configured on the *rate* of increase across
the fleet rather than absolute values from a single worker.
"""

from __future__ import annotations

import threading
from typing import Dict, Iterable, Tuple


_LabelKey = Tuple[Tuple[str, str], ...]


def _normalize_labels(labels: Dict[str, str] | None) -> _LabelKey:
    if not labels:
        return ()
    return tuple(sorted((str(k), str(v)) for k, v in labels.items()))


class Counter:
    """A monotonically increasing counter with optional labels."""

    def __init__(self, name: str, description: str, labelnames: Iterable[str] = ()):
        self.name = name
        self.description = description
        self.labelnames = tuple(labelnames)
        self._values: Dict[_LabelKey, float] = {}
        self._lock = threading.Lock()

    def inc(self, amount: float = 1.0, labels: Dict[str, str] | None = None) -> None:
        if amount < 0:
            raise ValueError("Counter increments must be non-negative")
        key = _normalize_labels(labels)
        with self._lock:
            self._values[key] = self._values.get(key, 0.0) + amount

    def snapshot(self) -> Dict[_LabelKey, float]:
        with self._lock:
            return dict(self._values)


class _Registry:
    def __init__(self) -> None:
        self._counters: Dict[str, Counter] = {}
        self._lock = threading.Lock()

    def counter(self, name: str, description: str, labelnames: Iterable[str] = ()) -> Counter:
        with self._lock:
            existing = self._counters.get(name)
            if existing is not None:
                return existing
            counter = Counter(name, description, labelnames)
            self._counters[name] = counter
            return counter

    def render_prometheus(self) -> str:
        lines = []
        with self._lock:
            counters = list(self._counters.values())
        for counter in counters:
            lines.append(f"# HELP {counter.name} {counter.description}")
            lines.append(f"# TYPE {counter.name} counter")
            snapshot = counter.snapshot()
            if not snapshot:
                lines.append(f"{counter.name} 0")
                continue
            for label_key, value in snapshot.items():
                if label_key:
                    rendered = ",".join(f'{k}="{_escape(v)}"' for k, v in label_key)
                    lines.append(f"{counter.name}{{{rendered}}} {value}")
                else:
                    lines.append(f"{counter.name} {value}")
        return "\n".join(lines) + "\n"


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


registry = _Registry()


# Counters defined by the application.
audit_record_failures_total = registry.counter(
    "audit_record_failures_total",
    "Number of audit-trail writes that raised an exception in apps.common.audit.record().",
    labelnames=("action", "entity_type"),
)

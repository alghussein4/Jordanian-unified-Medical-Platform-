"""Gunicorn config that wires up Prometheus multiprocess mode.

We need two pieces beyond what the default config gives us:

1. Wipe ``PROMETHEUS_MULTIPROC_DIR`` once in the master, *before* any
   worker forks, so a previous boot's shard files never bleed into the
   new fleet. Django settings also wipe on import, but at that point
   workers have already forked, so we'd race.
2. On every worker exit, call ``multiprocess.mark_process_dead(pid)``
   so the dead worker's gauges stop being summed in (counters survive,
   which is what we want for ``audit_record_failures_total``).
"""

from __future__ import annotations

import glob
import os


def on_starting(server):  # noqa: D401 — gunicorn hook signature
    prom_dir = os.environ.get("PROMETHEUS_MULTIPROC_DIR")
    if not prom_dir:
        return
    os.makedirs(prom_dir, exist_ok=True)
    for f in glob.glob(os.path.join(prom_dir, "*.db")):
        try:
            os.unlink(f)
        except OSError:
            pass


def child_exit(server, worker):  # noqa: D401 — gunicorn hook signature
    if not os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        return
    from prometheus_client import multiprocess  # local import: workers only

    multiprocess.mark_process_dead(worker.pid)

"""Minimal in-process request metrics (QA-OBS-002).

Production would export to Prometheus/OpenTelemetry; the prototype keeps counters in
memory per process, which is adequate for a single-replica demo and documented as such.
"""

from __future__ import annotations

import threading
from bisect import bisect_left
from collections import defaultdict

BUCKETS_MS = (5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000)


class RequestMetrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._count: dict[str, int] = defaultdict(int)
        self._errors: dict[str, int] = defaultdict(int)
        self._hist: dict[str, list[int]] = defaultdict(lambda: [0] * (len(BUCKETS_MS) + 1))

    def observe(self, route: str, status: int, duration_ms: float) -> None:
        with self._lock:
            self._count[route] += 1
            if status >= 500:
                self._errors[route] += 1
            self._hist[route][bisect_left(BUCKETS_MS, duration_ms)] += 1

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "buckets_ms": [*list(BUCKETS_MS), "+Inf"],
                "routes": {
                    route: {
                        "requests": self._count[route],
                        "server_errors": self._errors[route],
                        "latency_histogram": list(self._hist[route]),
                    }
                    for route in sorted(self._count)
                },
            }

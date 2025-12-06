"""
In-memory metrics counters.
Can be exposed to Prometheus/StatsD in the future.
"""
from collections import Counter
from typing import Dict

metrics_counter: Counter = Counter()


def inc(key: str, value: int = 1):
    metrics_counter[key] += value


def snapshot() -> Dict[str, int]:
    return dict(metrics_counter)

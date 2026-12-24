"""Standalone check of a finite stopping-time identity on binary strings.

No external input, adaptive decisions, network interfaces or saved sequences.
"""
import json
import math
import statistics
import time
import tracemalloc
from fractions import Fraction
from itertools import product


def enumerate_costs(n):
    # Zero denotes a failure. Visit each possible string once, in fixed order.
    counts = [0] * (n + 1)
    totals = [0] * (n + 1)
    for bits in product((0, 1), repeat=n):
        failures = bits.count(0)
        cost = bits.index(0) + 1 if failures else n
        counts[failures] += 1
        totals[failures] += cost
    return counts, totals


def check(n):
    counts, totals = enumerate_costs(n)
    groups = []
    for k, (count, total) in enumerate(zip(counts, totals)):
        # T exceeds j iff every failure lies after the first j positions.
        expected_total = sum(math.comb(n - j, k) for j in range(n))
        if count != math.comb(n, k) or total != expected_total:
            raise AssertionError((n, k, count, total, expected_total))
        groups.append(dict(failures=k, strings=count, mean=str(Fraction(total, count))))
    return groups


def benchmark(n):
    groups = check(n)
    elapsed = []
    for _ in range(7):
        start = time.perf_counter_ns()
        enumerate_costs(n)
        elapsed.append((time.perf_counter_ns() - start) / 1e6)
    # Measure allocations separately so tracing overhead is excluded from timing.
    tracemalloc.start()
    try:
        enumerate_costs(n)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return dict(width=n, strings=2**n, median_ms=statistics.median(elapsed),
                peak_traced_bytes=peak, groups=groups)


if __name__ == "__main__":
    print(json.dumps([benchmark(n) for n in (8, 12, 16)], indent=2))

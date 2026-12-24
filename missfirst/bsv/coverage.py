"""Arbitrary-precision IPv6 address-union arithmetic.

Coverage is a set of confirmed prefixes.  Each prefix is a half-open integer
interval over the 128-bit address space, so union sizes and marginal coverage
``w(Q, U) = |Q \\ U|`` are computed exactly with Python integers.  The
implementation mirrors ``catalog.py`` ``union_stats`` but maintains the union
incrementally for use inside the scheduler.
"""

from __future__ import annotations

from bisect import bisect_right
from typing import Iterable, List, Tuple

from .prefixes import Prefix, PREFIX_MASKS


def interval(prefix: Prefix) -> Tuple[int, int]:
    """Half-open ``[start, stop)`` address interval of a prefix."""
    network_int, prefix_len = prefix
    start = network_int & PREFIX_MASKS[prefix_len]
    size = 1 << (128 - prefix_len)
    return start, start + size


def _normalize(intervals: Iterable[Tuple[int, int]]) -> List[Tuple[int, int]]:
    """Merge sorted half-open intervals into disjoint form."""
    merged: List[Tuple[int, int]] = []
    for start, stop in sorted(intervals):
        if start >= stop:
            continue
        if merged and start <= merged[-1][1]:
            if stop > merged[-1][1]:
                merged[-1] = (merged[-1][0], stop)
        else:
            merged.append((start, stop))
    return merged


def union_size(prefixes: Iterable[Prefix]) -> int:
    """Exact address count of a prefix union."""
    return sum(stop - start for start, stop in _normalize(map(interval, prefixes)))


class CoverageUnion:
    """Incremental disjoint-interval coverage set with marginal queries."""

    __slots__ = ("_starts", "_stops")

    def __init__(self, initial: Iterable[Prefix] = ()):
        merged = _normalize(map(interval, initial))
        self._starts = [start for start, _ in merged]
        self._stops = [stop for _, stop in merged]

    def size(self) -> int:
        return sum(stop - start for start, stop in zip(self._starts, self._stops))

    def add(self, prefix: Prefix) -> bool:
        """Add one prefix; return True if it extended the union."""
        start, stop = interval(prefix)
        if start >= stop:
            return False
        before = self.size()
        self._starts.append(start)
        self._stops.append(stop)
        merged = _normalize(zip(self._starts, self._stops))
        self._starts = [a for a, _ in merged]
        self._stops = [b for _, b in merged]
        return self.size() > before

    def covered(self, prefix: Prefix) -> int:
        """Number of addresses of ``prefix`` already covered by the union."""
        start, stop = interval(prefix)
        total = 0
        i = bisect_right(self._starts, start) - 1
        i = max(i, 0)
        # Scan forward from the first interval that could overlap.
        while i < len(self._starts):
            s, e = self._starts[i], self._stops[i]
            if s >= stop:
                break
            total += min(e, stop) - max(s, start)
            i += 1
        return max(0, total)

    def marginal(self, prefix: Prefix) -> int:
        """``|P \\ U|``, the newly covered address mass of a confirmation."""
        start, stop = interval(prefix)
        return (stop - start) - self.covered(prefix)

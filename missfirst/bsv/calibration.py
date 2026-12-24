"""Calibration records, conditional frequency estimation, and scale selection.

Calibration units are complete 16-slot parent observations (optionally with two
pre-sampled child APDs), matching ``分层序贯验证方案`` §3 and the ToN manuscript.
The store estimates per-slot failure rates at three scales (pooled, four groups,
sixteen slots) and selects the scale by held-out Brier loss, and estimates a
child's independent pass rate conditioned on an observed parent event.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from .prefixes import Prefix, group_index, sample_address, sample_count
from .sampling import presample


SCALES = ("pooled", "groups", "slots")


@dataclass
class CalibrationUnit:
    unit_id: str
    kind: str  # "parent" (16 packets) or "parent_child" (48 packets)
    probe_type: str
    cohort: str
    parent: Prefix
    design: str  # "two_groups" or "uniform_pair" for parent_child, "" for parent
    parent_outcomes: Dict[int, int] = field(default_factory=dict)  # slot -> 0/1
    parent_order: Tuple[int, ...] = ()  # slots in sending order
    children: Tuple[Prefix, ...] = ()
    child_outcomes: Dict[Prefix, int] = field(default_factory=dict)  # child -> 0/1
    holdout: bool = False

    @property
    def packet_count(self) -> int:
        base = len(self.parent_order)
        return base + 16 * sum(1 for c in self.children if c in self.child_outcomes)


class CalibrationStore:
    """Indexed collection of calibration units plus the estimators over them."""

    def __init__(self, min_match: int = 3):
        self.units: List[CalibrationUnit] = []
        self.min_match = min_match

    def add(self, unit: CalibrationUnit) -> None:
        self.units.append(unit)

    def _full_units(self, probe_type: str, cohort: str) -> List[CalibrationUnit]:
        return [
            u
            for u in self.units
            if u.probe_type == probe_type and u.cohort == cohort and len(u.parent_outcomes) == 16
        ]

    def units_matching(
        self, probe_type: str, cohort: str, observed: Dict[int, int]
    ) -> List[CalibrationUnit]:
        return [
            u
            for u in self._full_units(probe_type, cohort)
            if all(u.parent_outcomes.get(slot) == value for slot, value in observed.items())
        ]

    def _marginal_rates(self, units: List[CalibrationUnit], scale: str) -> Dict[int, float]:
        rates: Dict[int, float] = {}
        for slot in range(16):
            if scale == "pooled":
                idxs = range(16)
            elif scale == "groups":
                idxs = range(group_index(slot) * 4, group_index(slot) * 4 + 4)
            else:
                idxs = (slot,)
            failures = total = 0
            for unit in units:
                for s in idxs:
                    if s in unit.parent_outcomes:
                        total += 1
                        failures += 0 if unit.parent_outcomes[s] else 1
            rates[slot] = failures / total if total else 0.5
        return rates

    def slot_failure_rates(
        self,
        probe_type: str,
        cohort: str,
        scale: str = "pooled",
        observed: Optional[Dict[int, int]] = None,
    ) -> Dict[int, float]:
        """Failure probability per unobserved slot at a scale, conditional on
        ``observed`` slot outcomes with fallback to the marginal estimate."""
        if scale not in SCALES:
            raise ValueError(f"unknown scale: {scale}")
        observed = observed or {}
        units = self.units_matching(probe_type, cohort, observed)
        if len(units) < self.min_match and observed:
            units = self.units_matching(probe_type, cohort, {})
        rates = self._marginal_rates(units, scale)
        return {slot: rates[slot] for slot in range(16) if slot not in observed}

    def child_pass_stats(self, probe_type: str, cohort: str, child: Prefix) -> Tuple[int, int]:
        """Return ``(passes, observed)`` for ``child`` across comparable units."""
        units = [
            u
            for u in self._full_units(probe_type, cohort)
            if child in u.child_outcomes
        ]
        passes = sum(1 for u in units if u.child_outcomes[child] == 1)
        return passes, len(units)

    def child_pass_rate(
        self,
        probe_type: str,
        cohort: str,
        child: Prefix,
        parent_observed: Dict[int, int],
    ) -> Optional[float]:
        """Estimated independent pass rate of ``child`` given a parent event."""
        units = [
            u
            for u in self.units_matching(probe_type, cohort, parent_observed)
            if child in u.child_outcomes
        ]
        if not units:
            return None
        passes = sum(1 for u in units if u.child_outcomes[child] == 1)
        return passes / len(units)

    def scale_scores(self, probe_type: str, cohort: str) -> Dict[str, float]:
        """Held-out Brier score for each scale (train on training, score on held-out)."""
        train = [u for u in self._full_units(probe_type, cohort) if not u.holdout]
        test = [u for u in self._full_units(probe_type, cohort) if u.holdout]
        scores: Dict[str, float] = {}
        for scale in SCALES:
            rates = self._marginal_rates(train, scale)
            squared = 0.0
            count = 0
            for unit in test:
                for slot, outcome in unit.parent_outcomes.items():
                    failure = 0 if outcome else 1
                    squared += (rates[slot] - failure) ** 2
                    count += 1
            scores[scale] = squared / count if count else float("inf")
        return scores

    def select_scale(self, probe_type: str, cohort: str) -> str:
        """Lowest-Brier scale; ties resolve to the coarser scale."""
        scores = self.scale_scores(probe_type, cohort)
        best = SCALES[0]
        best_score = scores[best]
        for scale in SCALES[1:]:
            if scores[scale] < best_score - 1e-12:
                best, best_score = scale, scores[scale]
        return best


def send_full_apd(prober, candidate: Prefix, run_seed: int, round_index: int) -> Tuple[Dict[int, int], Tuple[int, ...]]:
    """Send a full 16-slot APD (no early stop) and return outcomes plus order."""
    network_int, prefix_len = candidate
    addresses = presample(network_int, prefix_len, run_seed, prober.protocol, round_index)
    order = tuple(range(len(addresses)))
    outcomes: Dict[int, int] = {}
    for slot in order:
        outcomes[slot] = 1 if prober.probe_one(addresses[slot]) else 0
    return outcomes, order


def collect_calibration(
    prober,
    parents: Iterable[Prefix],
    run_seed: int,
    cohort: str = "",
    holdout: bool = False,
    holdout_every: int = 0,
    parent_child_ratio: float = 0.5,
) -> CalibrationStore:
    """Collect parent-only and parent-child calibration units for ``parents``.

    Each unit is a complete 16-slot parent APD; a ``parent_child_ratio`` fraction
    additionally samples two children (by the paper's two designs) and sends
    their independent APDs.  ``holdout`` tags every unit, or ``holdout_every``
    tags unit ``i`` as held-out when ``i % holdout_every == 0``.
    """
    import random

    store = CalibrationStore()
    rng = random.Random(run_seed)
    parents = list(parents)
    for index, parent in enumerate(parents):
        outcomes, order = send_full_apd(prober, parent, run_seed, index)
        is_holdout = holdout or (holdout_every and index % holdout_every == 0)
        if rng.random() >= parent_child_ratio:
            store.add(
                CalibrationUnit(
                    unit_id=f"cal-{index}", kind="parent", probe_type=prober.protocol,
                    cohort=cohort, parent=parent, design="",
                    parent_outcomes=outcomes, parent_order=order, holdout=is_holdout,
                )
            )
            continue
        design = "two_groups" if rng.random() < 0.5 else "uniform_pair"
        if design == "two_groups":
            groups = rng.sample(range(4), 2)
            children = tuple(
                _child_in_group(parent, rng.randrange(g * 4, g * 4 + 4)) for g in groups
            )
        else:
            nibbles = rng.sample(range(16), 2)
            children = tuple(_child_in_group(parent, n) for n in nibbles)
        child_outcomes = {}
        for child in children:
            child_out, _ = send_full_apd(prober, child, run_seed, 100_000 + index)
            child_outcomes[child] = 1 if all(child_out.values()) else 0
        store.add(
            CalibrationUnit(
                unit_id=f"cal-{index}", kind="parent_child", probe_type=prober.protocol,
                cohort=cohort, parent=parent, design=design,
                parent_outcomes=outcomes, parent_order=order,
                children=children, child_outcomes=child_outcomes, holdout=is_holdout,
            )
        )
    return store


def _child_in_group(parent: Prefix, nibble: int) -> Prefix:
    from .prefixes import child_prefix

    return child_prefix(parent, nibble)

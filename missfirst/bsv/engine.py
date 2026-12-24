"""MissFirst discovery engine (outer BSV scheduler + inner verifier + ledger).

The engine runs the serial abstraction of the manuscript: each step selects one
eligible candidate, sends its next slot, and reacts to the outcome (first miss
closes the round and indexes the counterexample; 16/16 confirms the prefix and
updates the coverage union).  Packets are charged on transmission.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .calibration import CalibrationStore
from .coverage import CoverageUnion
from .index import CounterexampleIndex
from .prefixes import Prefix, format_prefix, parse_address
from .sampling import presample
from .verifier import RoundState, Verifier


@dataclass
class EngineConfig:
    run_seed: int = 20261224
    probe_type: str = "icmp"
    budget: int = 10_000
    cohort: str = ""
    exploration_fraction: float = 0.0
    deferral: bool = True
    min_match: int = 3
    max_depth: int = 124
    rank_cap: int = 512  # number of top candidates scored per scheduling step


@dataclass
class RoundRecord:
    apd_id: int
    candidate: str
    end_state: str  # confirmed | failed | exhausted
    packets_sent: int
    first_failure_slot: Optional[int]
    first_failure_position: Optional[int]
    coverage_at_confirm: Optional[int]
    cumulative_packets: int


@dataclass
class RunResult:
    method: str
    probe_type: str
    config: dict
    rounds: List[RoundRecord] = field(default_factory=list)
    confirmations: List[Tuple[str, int, int]] = field(default_factory=list)  # (cidr, packets, coverage_added)
    calibration_store: Optional[CalibrationStore] = None
    checkpoints: List[Tuple[int, int]] = field(default_factory=list)  # (cumulative_packets, net_coverage)
    total_packets: int = 0
    calibration_packets: int = 0
    final_coverage: int = 0


def _wilson_upper(hits: int, total: int, z: float = 1.96) -> float:
    """Wilson score upper bound for a binomial proportion."""
    if total == 0:
        return 1.0
    p = hits / total
    denom = 1.0 + z * z / total
    center = p + z * z / (2 * total)
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return (center + margin) / denom


class MissFirstEngine:
    """Runs one discovery budget over a set of candidates."""

    def __init__(
        self,
        prober,
        candidates: Sequence,
        store: CalibrationStore,
        config: EngineConfig,
        coverage: Optional[CoverageUnion] = None,
    ):
        self.prober = prober
        self.candidates = list(candidates)
        self.store = store
        self.config = config
        self.coverage = coverage or CoverageUnion()
        self.verifier = Verifier(store, config.probe_type, config.cohort)
        self.index = CounterexampleIndex()
        self.rng = random.Random(config.run_seed)
        self._round_id = 0
        self._initial_size = self.coverage.size()
        # Lazy per-candidate caches (scored on demand so a large candidate frame
        # does not force an O(N) precompute of calibration lookups upfront).
        self._pass_cache: Dict[Prefix, Tuple[float, float]] = {}
        self._order_cache: Dict[Prefix, List[int]] = {}
        self._cost_cache: Dict[Prefix, float] = {}
        # Shortest prefixes carry the largest potential coverage, so a stable
        # sort by (prefix_len, network) orders the scoring shortlist.
        self._candidates = sorted(self.candidates, key=lambda c: (c.prefix[1], c.prefix[0]))

    def _order(self, prefix: Prefix) -> List[int]:
        order = self._order_cache.get(prefix)
        if order is None:
            addresses = presample(prefix[0], prefix[1], self.config.run_seed, self.config.probe_type, 0)
            fresh = RoundState(prefix, addresses, 0)
            order = self.verifier.planned_order(fresh, self.rng)
            self._order_cache[prefix] = order
        return order

    def _cost(self, prefix: Prefix) -> float:
        cost = self._cost_cache.get(prefix)
        if cost is None:
            addresses = presample(prefix[0], prefix[1], self.config.run_seed, self.config.probe_type, 0)
            fresh = RoundState(prefix, addresses, 0)
            cost = max(self.verifier.expected_remaining_cost(fresh, self.rng), 1e-9)
            self._cost_cache[prefix] = cost
        return cost

    def _pass(self, prefix: Prefix) -> Tuple[float, float]:
        value = self._pass_cache.get(prefix)
        if value is None:
            value = self._pass_prob(prefix)
            self._pass_cache[prefix] = value
        return value

    def _pass_prob(self, candidate: Prefix) -> Tuple[float, float]:
        """Return (point estimate, upper bound) of independent pass probability."""
        passes, total = self.store.child_pass_stats(
            self.config.probe_type, self.config.cohort, candidate
        )
        if total == 0:
            return 1.0, 1.0
        return passes / total, _wilson_upper(passes, total)

    def _score(self, prefix: Prefix) -> Tuple[float, float, int, float]:
        w = self.coverage.marginal(prefix)
        if w <= 0:
            return 0.0, 0.0, 0, 1.0
        point, upper = self._pass(prefix)
        cost = self._cost(prefix)
        return point * w / cost, point, w, upper

    def run(self) -> RunResult:
        config = self.config
        result = RunResult(method="MissFirst", probe_type=config.probe_type, config={
            "run_seed": config.run_seed, "budget": config.budget,
            "probe_type": config.probe_type, "cohort": config.cohort,
            "deferral": config.deferral, "min_match": config.min_match,
        })
        checkpoints = _checkpoint_fractions(config.budget)

        states: Dict[Prefix, RoundState] = {}
        for candidate in self._candidates:
            prefix = candidate.prefix
            if prefix in states:
                continue
            addresses = presample(prefix[0], prefix[1], config.run_seed, config.probe_type, 0)
            states[prefix] = RoundState(prefix, addresses, 0)

        pending = [p for p in states]
        sent = 0

        while sent < config.budget and pending:
            ranked = self._rank(pending)
            if not ranked:
                break
            prefix = ranked[0].prefix
            state = states[prefix]
            resolved = False
            for slot in self._order(prefix):
                if slot in state.sent:
                    continue
                address = state.addresses[slot]
                success = self.prober.probe_one(address)
                sent += 1
                state.sent[slot] = 1 if success else 0
                state.order.append(slot)
                self._record_checkpoints(result, checkpoints, sent)
                if not success:
                    self._close_failed(result, prefix, state, sent)
                    self.index.insert(parse_address(address), {
                        "candidate": format_prefix(*prefix),
                        "slot": slot, "position": len(state.order),
                        "probe_type": config.probe_type,
                    })
                    pending.remove(prefix)
                    resolved = True
                    break
                if sent >= config.budget:
                    resolved = True
                    break
            if not resolved:
                self._confirm(result, prefix, state, sent)
                pending.remove(prefix)

        result.total_packets = sent
        result.final_coverage = self.coverage.size() - self._initial_size
        result.calibration_store = self.store
        return result

    def _record_checkpoints(self, result, checkpoints, sent) -> None:
        for checkpoint in list(checkpoints):
            if sent >= checkpoint:
                result.checkpoints.append((sent, self.coverage.size() - self._initial_size))
                checkpoints.remove(checkpoint)

    def _rank(self, pending: List[Prefix]) -> List:
        scored = []
        # Score only the top ``rank_cap`` candidates by the coverage order; the
        # full candidate frame can be far larger than the planning shortlist.
        for prefix in pending[: self.config.rank_cap]:
            score, point, w, upper = self._score(prefix)
            if w <= 0:
                continue
            scored.append(_Scored(prefix, score, point, w, upper))
        scored.sort(key=lambda s: (-s.score, s.prefix[0], s.prefix[1]))
        if self.config.deferral and scored:
            best_gain = scored[0].point * scored[0].w
            kept = [scored[0]]
            for s in scored[1:]:
                if s.upper * s.w >= best_gain:
                    kept.append(s)
            scored = kept
        return scored

    def _confirm(self, result, prefix: Prefix, state: RoundState, sent: int) -> None:
        added = self.coverage.marginal(prefix)
        self.coverage.add(prefix)
        result.confirmations.append((format_prefix(*prefix), sent, added))
        result.rounds.append(
            RoundRecord(
                apd_id=self._round_id, candidate=format_prefix(*prefix),
                end_state="confirmed", packets_sent=len(state.sent),
                first_failure_slot=None, first_failure_position=None,
                coverage_at_confirm=added, cumulative_packets=sent,
            )
        )
        self._round_id += 1

    def _close_failed(self, result, prefix: Prefix, state: RoundState, sent: int) -> None:
        result.rounds.append(
            RoundRecord(
                apd_id=self._round_id, candidate=format_prefix(*prefix),
                end_state="failed", packets_sent=len(state.sent),
                first_failure_slot=state.failed_slot,
                first_failure_position=state.first_failure_position,
                coverage_at_confirm=None, cumulative_packets=sent,
            )
        )
        self._round_id += 1


@dataclass
class _Scored:
    prefix: Prefix
    score: float
    point: float
    w: int
    upper: float


def _checkpoint_fractions(budget: int, fractions=(0.01, 0.05, 0.10, 0.25, 0.50, 1.0)) -> List[int]:
    return [int(budget * f) for f in fractions]
